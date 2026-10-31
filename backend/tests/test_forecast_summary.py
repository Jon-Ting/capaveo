"""Forward forecast API tests: fixed full periods, budget signals, and isolation."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

NOW = datetime(2026, 1, 7, 10, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _fixed_forecast_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep API forecast boundaries deterministic for every test."""
    import app.services.forecast_summary as forecast_service

    monkeypatch.setattr(forecast_service, "_utc_now", lambda: NOW)


def _mk_event(
    client: TestClient,
    start: str,
    end: str,
    *,
    energy: str = "0",
    money: str = "0",
    rrule: str | None = None,
    tag_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Create an event carrying optional recurrence and tags."""
    payload: dict[str, Any] = {
        "title": "e",
        "start_at": start,
        "end_at": end,
        "costs": [
            {"resource_key": "energy", "estimated_amount": energy},
            {"resource_key": "money", "estimated_amount": money},
        ],
    }
    if rrule:
        payload["rrule"] = rrule
    if tag_ids:
        payload["tag_ids"] = tag_ids
    response = client.post("/events", json=payload)
    assert response.status_code == 201
    return response.json()


def _assessment(
    period: dict[str, Any], resource_key: str, tag: str | None = None
) -> dict[str, Any]:
    """Return the unique matching assessment from a forecast period."""
    return next(
        assessment
        for assessment in period["assessments"]
        if assessment["resource_key"] == resource_key and assessment["tag"] == tag
    )


def test_forecast_requires_auth(client: TestClient) -> None:
    """Forecasts remain protected like every personal-data aggregate endpoint."""
    assert client.get("/aggregates/forecast").status_code == 401


def test_default_forecast_has_eight_densified_full_weeks(auth_client: TestClient) -> None:
    """The default starts next Monday and includes empty weeks as zero buckets."""
    response = auth_client.get("/aggregates/forecast")
    assert response.status_code == 200
    body = response.json()
    assert body["granularity"] == "week"
    assert body["start"].startswith("2026-01-12T00:00:00")
    assert len(body["periods"]) == 8
    assert body["periods"][0]["period"] == "2026-01-12"
    assert body["periods"][-1]["period"] == "2026-03-02"
    assert all(float(period["totals"]["energy"]) == 0 for period in body["periods"])
    assert body["baseline"] is None


def test_forecast_uses_densified_historical_baseline(auth_client: TestClient) -> None:
    """A prior event is averaged across both historical weeks, including the empty one."""
    _mk_event(
        auth_client,
        "2026-01-05T09:00:00+00:00",
        "2026-01-05T10:00:00+00:00",
        energy="5",
    )
    _mk_event(
        auth_client,
        "2026-01-12T09:00:00+00:00",
        "2026-01-12T10:00:00+00:00",
        energy="10",
    )

    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 2}
    ).json()
    first, second = body["periods"]
    assert [period["period"] for period in body["periods"]] == ["2026-01-12", "2026-01-19"]
    assert float(body["baseline"]["energy"]) == 2.5
    assert float(first["totals"]["energy"]) == 10.0
    assert float(second["totals"]["energy"]) == 0.0
    assessment = _assessment(first, "energy")
    assert assessment["basis"] == "baseline"
    assert assessment["status"] == "heavy"
    assert float(assessment["anchor"]) == 2.5


def test_recurrence_exdate_and_terminal_boundary_are_excluded(auth_client: TestClient) -> None:
    """EXDATE and the half-open terminal boundary prevent extra forecast load."""
    event = _mk_event(
        auth_client,
        "2026-01-12T09:00:00+00:00",
        "2026-01-12T10:00:00+00:00",
        energy="3",
        rrule="FREQ=WEEKLY;COUNT=3",
    )
    cancel = auth_client.post(
        f"/events/{event['id']}/cancel-occurrence",
        json={"occurrence_start": "2026-01-19T09:00:00+00:00"},
    )
    assert cancel.status_code == 200
    _mk_event(
        auth_client,
        "2026-01-26T09:00:00+00:00",
        "2026-01-26T10:00:00+00:00",
        energy="99",
    )

    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 2}
    ).json()
    assert [float(period["totals"]["energy"]) for period in body["periods"]] == [3.0, 0.0]


def test_global_near_and_tag_over_budget_signals(auth_client: TestClient) -> None:
    """Global and tag budgets produce distinct, explainable capacity signals."""
    family = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    assert (
        auth_client.post(
            "/budgets",
            json={"resource_key": "energy", "granularity": "week", "limit_amount": "10"},
        ).status_code
        == 201
    )
    assert (
        auth_client.post(
            "/budgets",
            json={
                "resource_key": "energy",
                "granularity": "week",
                "limit_amount": "5",
                "tag_id": family,
            },
        ).status_code
        == 201
    )
    _mk_event(
        auth_client,
        "2026-01-12T09:00:00+00:00",
        "2026-01-12T10:00:00+00:00",
        energy="6",
        tag_ids=[family],
    )
    _mk_event(
        auth_client,
        "2026-01-13T09:00:00+00:00",
        "2026-01-13T10:00:00+00:00",
        energy="2",
    )

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert _assessment(first, "energy")["status"] == "near"
    family_assessment = _assessment(first, "energy", tag="Family")
    assert family_assessment["status"] == "over"
    assert first["breaches"][0]["tag"] == "Family"


def test_restorative_energy_never_reads_as_budget_danger(auth_client: TestClient) -> None:
    """Signed negative energy is explicitly restorative and does not breach a budget."""
    assert (
        auth_client.post(
            "/budgets",
            json={"resource_key": "energy", "granularity": "week", "limit_amount": "1"},
        ).status_code
        == 201
    )
    _mk_event(
        auth_client,
        "2026-01-12T09:00:00+00:00",
        "2026-01-12T10:00:00+00:00",
        energy="-5",
    )

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert _assessment(first, "energy")["status"] == "restorative"
    assert first["breaches"] == []


def test_no_history_marks_non_budget_assessments_unavailable(auth_client: TestClient) -> None:
    """A new user with future plans is not compared to an invented zero baseline."""
    _mk_event(
        auth_client,
        "2026-01-12T09:00:00+00:00",
        "2026-01-12T10:00:00+00:00",
        energy="2",
    )
    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert _assessment(first, "energy")["status"] == "unavailable"


@pytest.mark.parametrize(
    ("tz", "now", "granularity", "start", "periods", "end"),
    [
        # Next local Monday is 28 Sep (AEST); the week after starts on AEDT, an hour earlier
        # in UTC, so the DST week is 167 h long.
        (
            "Australia/Sydney",
            datetime(2026, 9, 23, 10, 30, tzinfo=UTC),
            "week",
            datetime(2026, 9, 27, 14, tzinfo=UTC),
            ["2026-09-28", "2026-10-05"],
            datetime(2026, 10, 11, 13, tzinfo=UTC),
        ),
        (
            "Australia/Sydney",
            datetime(2026, 9, 23, 10, 30, tzinfo=UTC),
            "month",
            datetime(2026, 9, 30, 14, tzinfo=UTC),
            ["2026-10", "2026-11"],
            datetime(2026, 11, 30, 13, tzinfo=UTC),
        ),
        # Chicago's DST ends on Sun 1 Nov, so that local day is 25 h long.
        (
            "America/Chicago",
            datetime(2026, 10, 31, 12, tzinfo=UTC),
            "day",
            datetime(2026, 11, 1, 5, tzinfo=UTC),
            ["2026-11-01", "2026-11-02"],
            datetime(2026, 11, 3, 6, tzinfo=UTC),
        ),
    ],
)
def test_forecast_periods_follow_local_boundaries(
    auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tz: str,
    now: datetime,
    granularity: str,
    start: datetime,
    periods: list[str],
    end: datetime,
) -> None:
    """Periods start at local midnight, Monday 00:00 or the 1st, whatever DST does."""
    import app.services.forecast_summary as forecast_service

    monkeypatch.setattr(forecast_service, "_utc_now", lambda: now)
    auth_client.patch("/auth/me", json={"timezone": tz})
    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": granularity, "periods": 2}
    ).json()
    assert datetime.fromisoformat(body["start"]) == start
    assert [period["period"] for period in body["periods"]] == periods
    assert datetime.fromisoformat(body["end"]) == end


def test_forecast_budget_uses_the_local_week(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mon 08:00 and Sun 20:00 in Sydney land in one forecast week and breach together."""
    import app.services.forecast_summary as forecast_service

    monkeypatch.setattr(
        forecast_service, "_utc_now", lambda: datetime(2026, 9, 23, 10, 30, tzinfo=UTC)
    )
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    auth_client.post(
        "/budgets", json={"resource_key": "energy", "granularity": "week", "limit_amount": "5"}
    )
    # In UTC these are Sun 27 Sep 22:00 and Sun 4 Oct 09:00: two different weeks.
    _mk_event(auth_client, "2026-09-28T08:00:00+10:00", "2026-09-28T09:00:00+10:00", energy="3")
    _mk_event(auth_client, "2026-10-04T20:00:00+11:00", "2026-10-04T21:00:00+11:00", energy="3")

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert first["period"] == "2026-09-28"
    assert float(first["totals"]["energy"]) == 6.0
    assert _assessment(first, "energy")["status"] == "over"
    assert [breach["period"] for breach in first["breaches"]] == ["2026-09-28"]


def test_forecast_validates_query_bounds(auth_client: TestClient) -> None:
    """The client cannot request unbounded recurrence expansion or unsupported buckets."""
    assert auth_client.get("/aggregates/forecast", params={"periods": 0}).status_code == 422
    assert auth_client.get("/aggregates/forecast", params={"periods": 53}).status_code == 422
    assert (
        auth_client.get("/aggregates/forecast", params={"granularity": "year"}).status_code == 422
    )


def test_forecast_isolates_users(auth_client: TestClient, db: Any) -> None:
    """Another user's future event cannot change the current user's forecast."""
    from app.models.event import Event, EventCost
    from app.models.user import User
    from app.repositories.resource_types import resource_type_by_key

    _mk_event(
        auth_client,
        "2026-01-12T09:00:00+00:00",
        "2026-01-12T10:00:00+00:00",
        energy="1",
    )
    other = User(email="other-forecast@example.com", hashed_password="x")
    energy_type = resource_type_by_key(db, "energy")
    assert energy_type is not None
    other_event = Event(
        user=other,
        title="other user's event",
        start_at=datetime(2026, 1, 12, 9, tzinfo=UTC),
        end_at=datetime(2026, 1, 12, 10, tzinfo=UTC),
        costs=[EventCost(resource_type_id=energy_type.id, estimated_amount=Decimal("99"))],
    )
    db.add(other_event)
    db.commit()

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert float(first["totals"]["energy"]) == 1.0
