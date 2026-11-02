"""Forward forecast API tests: current+upcoming periods, baseline building, and isolation."""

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


def test_default_forecast_starts_with_the_current_week(auth_client: TestClient) -> None:
    """The window opens on the current local week so "this week" always appears."""
    response = auth_client.get("/aggregates/forecast")
    assert response.status_code == 200
    body = response.json()
    assert body["granularity"] == "week"
    # NOW is Wed 7 Jan 2026; the current week starts Mon 5 Jan.
    assert body["start"].startswith("2026-01-05T00:00:00")
    assert len(body["periods"]) == 8
    assert body["periods"][0]["period"] == "2026-01-05"
    assert body["periods"][-1]["period"] == "2026-02-23"
    assert all(float(period["totals"]["energy"]) == 0 for period in body["periods"])
    assert body["baseline"] is None


def test_current_period_counts_only_load_from_now_on(auth_client: TestClient) -> None:
    """Earlier-this-week events that already happened don't inflate the current period."""
    # NOW is Wed 7 Jan 10:30 UTC. Mon 5 Jan is in the past; Fri 9 Jan is still ahead.
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", energy="4")
    _mk_event(auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T10:00:00+00:00", energy="3")

    current = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert current["period"] == "2026-01-05"
    assert float(current["totals"]["energy"]) == 3.0


def test_thin_history_shows_a_neutral_building_signal(auth_client: TestClient) -> None:
    """Fewer than four complete past weeks reads as "building", not "heavy"."""
    # One past week (29 Dec) and a planned current-week event: not enough baseline yet.
    _mk_event(auth_client, "2025-12-30T09:00:00+00:00", "2025-12-30T10:00:00+00:00", energy="5")
    _mk_event(auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T11:00:00+00:00", energy="2")

    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()
    assert body["baseline"] is None
    assessment = _assessment(body["periods"][0], "energy")
    assert assessment["status"] == "building"
    assert assessment["basis"] == "building"


def test_baseline_averages_complete_past_periods_once_there_is_enough_history(
    auth_client: TestClient,
) -> None:
    """With four complete past weeks the forecast compares against their mean."""
    # Four complete weeks before the current one (Mon 5 Jan): 1, 8, 15, 22 Dec.
    for day, energy in [("2025-12-01", "4"), ("2025-12-08", "4"), ("2025-12-15", "4")]:
        _mk_event(auth_client, f"{day}T09:00:00+00:00", f"{day}T10:00:00+00:00", energy=energy)
    # An empty fourth week (22 Dec) is counted as zero in the baseline.
    # First event is 1 Dec: 5 complete past weeks, so the window averages over them.
    planned = _mk_event(
        auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T10:00:00+00:00", energy="5"
    )
    assert planned

    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()
    assert body["baseline"] is not None
    # 12 energy over 5 complete past weeks (29 Dec week is empty too) = 2.4.
    assert float(body["baseline"]["energy"]) == pytest.approx(2.4)
    assessment = _assessment(body["periods"][0], "energy")
    assert assessment["basis"] == "baseline"
    assert assessment["status"] == "heavy"
    assert float(assessment["anchor"]) == pytest.approx(2.4)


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

    # Window is current week (5 Jan) + next (12 Jan); the series lands on 12 Jan only.
    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 2}
    ).json()
    assert [period["period"] for period in body["periods"]] == ["2026-01-05", "2026-01-12"]
    assert [float(period["totals"]["energy"]) for period in body["periods"]] == [0.0, 3.0]


def test_global_near_and_tag_over_budget_signals(auth_client: TestClient) -> None:
    """Global and tag budgets produce distinct, explainable capacity signals."""
    family = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    assert (
        auth_client.post(
            "/budgets",
            json={"resource_key": "energy", "granularity": "week", "limit_amount": "8"},
        ).status_code
        == 201
    )
    assert (
        auth_client.post(
            "/budgets",
            json={
                "resource_key": "energy",
                "granularity": "week",
                "limit_amount": "4",
                "tag_id": family,
            },
        ).status_code
        == 201
    )
    # Energy is on the fixed -5..+5 scale (D2); the family event alone tops its budget.
    _mk_event(
        auth_client,
        "2026-01-09T09:00:00+00:00",
        "2026-01-09T10:00:00+00:00",
        energy="5",
        tag_ids=[family],
    )
    _mk_event(
        auth_client,
        "2026-01-09T11:00:00+00:00",
        "2026-01-09T12:00:00+00:00",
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
        "2026-01-09T09:00:00+00:00",
        "2026-01-09T10:00:00+00:00",
        energy="-5",
    )

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert _assessment(first, "energy")["status"] == "restorative"
    assert first["breaches"] == []


def test_no_history_marks_non_budget_assessments_building(auth_client: TestClient) -> None:
    """A new user with future plans is not compared to an invented zero baseline."""
    _mk_event(
        auth_client,
        "2026-01-09T09:00:00+00:00",
        "2026-01-09T10:00:00+00:00",
        energy="2",
    )
    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert _assessment(first, "energy")["status"] == "building"


@pytest.mark.parametrize(
    ("tz", "now", "granularity", "start", "periods", "end"),
    [
        # Current local week is 21 Sep (AEST); the following week starts on AEDT, an hour
        # earlier in UTC, so the DST week is 167 h long.
        (
            "Australia/Sydney",
            datetime(2026, 9, 23, 10, 30, tzinfo=UTC),
            "week",
            datetime(2026, 9, 20, 14, tzinfo=UTC),
            ["2026-09-21", "2026-09-28"],
            datetime(2026, 10, 4, 13, tzinfo=UTC),
        ),
        (
            "Australia/Sydney",
            datetime(2026, 9, 23, 10, 30, tzinfo=UTC),
            "month",
            datetime(2026, 8, 31, 14, tzinfo=UTC),
            ["2026-09", "2026-10"],
            datetime(2026, 10, 31, 13, tzinfo=UTC),
        ),
        # Chicago's DST ends on Sun 1 Nov, so that local day is 25 h long.
        (
            "America/Chicago",
            datetime(2026, 10, 31, 12, tzinfo=UTC),
            "day",
            datetime(2026, 10, 31, 5, tzinfo=UTC),
            ["2026-10-31", "2026-11-01"],
            datetime(2026, 11, 2, 6, tzinfo=UTC),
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
    """The window opens on the current local period at local midnight, whatever DST does."""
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
    """Thu 08:00 and Sun 20:00 in Sydney land in one forecast week and breach together."""
    import app.services.forecast_summary as forecast_service

    monkeypatch.setattr(
        forecast_service, "_utc_now", lambda: datetime(2026, 9, 23, 10, 30, tzinfo=UTC)
    )
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    auth_client.post(
        "/budgets", json={"resource_key": "energy", "granularity": "week", "limit_amount": "5"}
    )
    # Both fall in the current Sydney week (Mon 21 Sep) and after now (23 Sep 10:30 UTC).
    _mk_event(auth_client, "2026-09-24T08:00:00+10:00", "2026-09-24T09:00:00+10:00", energy="3")
    _mk_event(auth_client, "2026-09-27T20:00:00+10:00", "2026-09-27T21:00:00+10:00", energy="3")

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert first["period"] == "2026-09-21"
    assert float(first["totals"]["energy"]) == 6.0
    assert _assessment(first, "energy")["status"] == "over"
    assert [breach["period"] for breach in first["breaches"]] == ["2026-09-21"]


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
        "2026-01-09T09:00:00+00:00",
        "2026-01-09T10:00:00+00:00",
        energy="1",
    )
    other = User(email="other-forecast@example.com", hashed_password="x")
    energy_type = resource_type_by_key(db, "energy")
    assert energy_type is not None
    other_event = Event(
        user=other,
        title="other user's event",
        start_at=datetime(2026, 1, 9, 9, tzinfo=UTC),
        end_at=datetime(2026, 1, 9, 10, tzinfo=UTC),
        costs=[EventCost(resource_type_id=energy_type.id, estimated_amount=Decimal("99"))],
    )
    db.add(other_event)
    db.commit()

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert float(first["totals"]["energy"]) == 1.0


def test_sustainable_level_is_used_instead_of_the_baseline(auth_client: TestClient) -> None:
    """With a weekly sustainable level and no budget, the forecast anchors on that level."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "4"})
    # A planned 5-energy week (no past history at all): the sustainable level still applies.
    _mk_event(auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T10:00:00+00:00", energy="5")

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assessment = _assessment(first, "energy")
    assert assessment["basis"] == "sustainable"
    assert float(assessment["anchor"]) == pytest.approx(4.0)
    # 5 >= 4 reads heavy; without the level a new user would read "building".
    assert assessment["status"] == "heavy"


def test_sustainable_level_reads_manageable_below_target(auth_client: TestClient) -> None:
    """Load under the sustainable level is manageable, not heavy."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "10"})
    _mk_event(auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T10:00:00+00:00", energy="3")

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assessment = _assessment(first, "energy")
    assert assessment["basis"] == "sustainable"
    assert assessment["status"] == "manageable"


def test_energy_budget_beats_the_sustainable_level(auth_client: TestClient) -> None:
    """A global energy budget takes precedence over the sustainable level."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "4"})
    auth_client.post(
        "/budgets", json={"resource_key": "energy", "granularity": "week", "limit_amount": "10"}
    )
    _mk_event(auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T10:00:00+00:00", energy="5")

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assessment = _assessment(first, "energy")
    assert assessment["basis"] == "budget"
    assert float(assessment["anchor"]) == pytest.approx(10.0)


def test_sustainable_level_scales_per_day(auth_client: TestClient) -> None:
    """A weekly level is divided by seven for a day forecast."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "7"})
    # NOW is Wed 7 Jan 10:30 UTC; this lands in tomorrow's (8 Jan) day period.
    _mk_event(auth_client, "2026-01-08T09:00:00+00:00", "2026-01-08T10:00:00+00:00", energy="1")

    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": "day", "periods": 2}
    ).json()
    day = next(period for period in body["periods"] if period["period"] == "2026-01-08")
    assessment = _assessment(day, "energy")
    assert assessment["basis"] == "sustainable"
    assert float(assessment["anchor"]) == pytest.approx(1.0)  # 7 / 7


def test_sustainable_level_scales_per_month(auth_client: TestClient) -> None:
    """A weekly level is multiplied by the calendar month's day count for a month forecast."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "7"})
    _mk_event(auth_client, "2026-01-20T09:00:00+00:00", "2026-01-20T10:00:00+00:00", energy="1")

    body = auth_client.get(
        "/aggregates/forecast", params={"granularity": "month", "periods": 1}
    ).json()
    month = next(period for period in body["periods"] if period["period"] == "2026-01")
    assessment = _assessment(month, "energy")
    assert assessment["basis"] == "sustainable"
    # January has 31 days: 7 * 31 / 7 = 31.
    assert float(assessment["anchor"]) == pytest.approx(31.0)


def test_sustainable_level_keeps_restorative_energy_restorative(auth_client: TestClient) -> None:
    """Negative (restorative) energy reads restorative even under a sustainable level."""
    auth_client.patch("/auth/me", json={"sustainable_weekly_energy": "4"})
    _mk_event(auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T10:00:00+00:00", energy="-3")

    first = auth_client.get(
        "/aggregates/forecast", params={"granularity": "week", "periods": 1}
    ).json()["periods"][0]
    assert _assessment(first, "energy")["status"] == "restorative"
