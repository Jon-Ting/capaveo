"""Actuals logged per occurrence: one occurrence's actual never spreads to the others."""

from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.models.occurrence_actual import OccurrenceActual
from tests.conftest import register_and_login

# A weekly Monday 09:00 series for a Sydney user (the event takes the user's zone).
# Sydney's DST ends on 5 Apr 2026, so 09:00 is 22:00 UTC before it and 23:00 UTC after.
SERIES = {
    "title": "Team standup",
    "start_at": "2026-03-02T09:00:00+11:00",
    "end_at": "2026-03-02T09:30:00+11:00",
    "rrule": "FREQ=WEEKLY;COUNT=8",
    "costs": [
        {"resource_key": "energy", "estimated_amount": "2"},
        {"resource_key": "money", "estimated_amount": "10"},
    ],
}
MAR_16 = "2026-03-15T22:00:00Z"  # Mon 16 Mar 09:00 AEDT
APR_13 = "2026-04-12T23:00:00Z"  # Mon 13 Apr 09:00 AEST

ONE_OFF = {
    "title": "Workshop",
    "start_at": "2026-03-04T10:00:00+11:00",
    "end_at": "2026-03-04T12:00:00+11:00",
    "costs": [{"resource_key": "energy", "estimated_amount": "5"}],
}
ONE_OFF_START = "2026-03-03T23:00:00Z"


def _create(client: Any, payload: dict[str, Any]) -> str:
    resp = client.post("/events", json=payload)
    assert resp.status_code == 201
    return resp.json()["id"]


def _put(client: Any, event_id: str, occurrence_start: str, **amounts: str) -> Any:
    actuals = [{"resource_key": key, "actual_amount": value} for key, value in amounts.items()]
    return client.put(
        f"/events/{event_id}/actuals",
        json={"occurrence_start": occurrence_start, "actuals": actuals},
    )


def _get(client: Any, event_id: str, occurrence_start: str) -> Any:
    return client.get(f"/events/{event_id}/actuals", params={"occurrence_start": occurrence_start})


def _logged(resp: Any) -> dict[str, Decimal]:
    assert resp.status_code == 200
    return {a["resource_key"]: Decimal(a["actual_amount"]) for a in resp.json()["actuals"]}


def _weeks(client: Any) -> dict[str, dict[str, Any]]:
    """The weeks of March and April that have an occurrence (empty weeks come back as zeros)."""
    buckets = client.get(
        "/aggregates",
        params={
            "start": "2026-03-01T00:00:00Z",
            "end": "2026-04-30T00:00:00Z",
            "granularity": "week",
        },
    ).json()
    return {b["period"]: b for b in buckets if b["occurrence_count"]}


def _stored(db: Any) -> int:
    return len(db.scalars(select(OccurrenceActual)).all())


def test_actuals_require_auth(client: Any) -> None:
    assert _get(client, "00000000-0000-0000-0000-000000000000", MAR_16).status_code == 401
    assert _put(client, "00000000-0000-0000-0000-000000000000", MAR_16).status_code == 401


def test_an_occurrence_starts_without_actuals(sydney_client: Any) -> None:
    eid = _create(sydney_client, SERIES)
    assert _logged(_get(sydney_client, eid, MAR_16)) == {}


def test_logging_one_occurrence_changes_only_its_week(sydney_client: Any) -> None:
    """The review's bug: an actual on one occurrence appeared on every week of the series."""
    eid = _create(sydney_client, SERIES)

    resp = _put(sydney_client, eid, MAR_16, energy="4")

    assert resp.status_code == 200
    assert resp.json()["occurrence_start"] == MAR_16
    weeks = _weeks(sydney_client)
    assert len(weeks) == 8  # every week still has its estimate
    logged = weeks.pop("2026-03-16")
    assert Decimal(logged["actual"]["energy"]) == Decimal("4")
    assert Decimal(logged["variance"]["energy"]) == Decimal("2")  # 4 - 2
    assert all(w["actual"]["energy"] is None for w in weeks.values())
    assert all(w["variance"]["energy"] is None for w in weeks.values())


def test_occurrences_after_the_dst_change_take_their_own_actual(sydney_client: Any) -> None:
    eid = _create(sydney_client, SERIES)
    _put(sydney_client, eid, MAR_16, energy="4")
    assert _put(sydney_client, eid, APR_13, energy="-1").status_code == 200

    weeks = _weeks(sydney_client)
    assert Decimal(weeks["2026-03-16"]["actual"]["energy"]) == Decimal("4")
    assert Decimal(weeks["2026-04-13"]["actual"]["energy"]) == Decimal("-1")
    occurrences = sydney_client.get(
        "/events/occurrences",
        params={"start": "2026-03-01T00:00:00Z", "end": "2026-04-30T00:00:00Z"},
    ).json()
    actual_by_start = {
        o["start_at"]: next(c["actual_amount"] for c in o["costs"] if c["resource_key"] == "energy")
        for o in occurrences
    }
    assert {start for start, actual in actual_by_start.items() if actual is not None} == {
        MAR_16,
        APR_13,
    }


def test_put_replaces_the_occurrence_actuals(sydney_client: Any) -> None:
    eid = _create(sydney_client, SERIES)
    assert _logged(_put(sydney_client, eid, MAR_16, energy="3", money="10")) == {
        "energy": Decimal("3"),
        "money": Decimal("10"),
    }
    # A resource left out is cleared; the other one is updated.
    assert _logged(_put(sydney_client, eid, MAR_16, energy="4")) == {"energy": Decimal("4")}
    assert _logged(_get(sydney_client, eid, MAR_16)) == {"energy": Decimal("4")}
    assert _logged(_put(sydney_client, eid, MAR_16)) == {}


def test_a_time_that_is_not_an_occurrence_is_rejected(sydney_client: Any) -> None:
    series = _create(sydney_client, SERIES)
    one_off = _create(sydney_client, ONE_OFF)
    ten_am = "2026-03-15T23:00:00Z"  # Mon 16 Mar 10:00, an hour after the occurrence

    assert _put(sydney_client, series, ten_am, energy="4").status_code == 422
    assert _get(sydney_client, series, ten_am).status_code == 422
    assert _put(sydney_client, one_off, MAR_16, energy="4").status_code == 422
    assert _logged(_put(sydney_client, one_off, ONE_OFF_START, energy="4")) == {
        "energy": Decimal("4")
    }


def test_a_cancelled_occurrence_takes_no_actual_and_its_old_one_stops_counting(
    sydney_client: Any, db: Any
) -> None:
    eid = _create(sydney_client, SERIES)
    _put(sydney_client, eid, MAR_16, energy="4")

    cancel = sydney_client.post(
        f"/events/{eid}/cancel-occurrence", json={"occurrence_start": MAR_16}
    )

    assert cancel.status_code == 200
    assert all(w["actual"]["energy"] is None for w in _weeks(sydney_client).values())
    assert _get(sydney_client, eid, MAR_16).status_code == 422
    assert _put(sydney_client, eid, MAR_16, energy="5").status_code == 422
    assert _stored(db) == 1  # kept, not deleted


def test_another_users_event_is_not_found(sydney_client: Any) -> None:
    eid = _create(sydney_client, SERIES)
    register_and_login(sydney_client, "intruder@example.com")

    assert _get(sydney_client, eid, MAR_16).status_code == 404
    assert _put(sydney_client, eid, MAR_16, energy="4").status_code == 404


def test_amounts_are_validated(sydney_client: Any) -> None:
    eid = _create(sydney_client, SERIES)
    assert _logged(_put(sydney_client, eid, MAR_16, energy="-2")) == {"energy": Decimal("-2")}
    assert _put(sydney_client, eid, MAR_16, money="-1").status_code == 422
    # Actual energy is on the same fixed -5..+5 scale as an estimate (D2).
    assert _logged(_put(sydney_client, eid, MAR_16, energy="-5")) == {"energy": Decimal("-5")}
    assert _logged(_put(sydney_client, eid, MAR_16, energy="5")) == {"energy": Decimal("5")}
    assert _put(sydney_client, eid, MAR_16, energy="6").status_code == 422
    assert _put(sydney_client, eid, MAR_16, energy="-5.5").status_code == 422
    assert _put(sydney_client, eid, MAR_16, time="1").status_code == 422
    duplicate = sydney_client.put(
        f"/events/{eid}/actuals",
        json={
            "occurrence_start": MAR_16,
            "actuals": [
                {"resource_key": "energy", "actual_amount": "1"},
                {"resource_key": "energy", "actual_amount": "2"},
            ],
        },
    )
    assert duplicate.status_code == 422
    assert _put(sydney_client, eid, MAR_16, money="1e10").status_code == 422


def test_event_costs_no_longer_take_an_actual(sydney_client: Any) -> None:
    """An old client's series-wide actual is refused, not silently dropped."""
    payload = {
        **ONE_OFF,
        "costs": [{"resource_key": "energy", "estimated_amount": "5", "actual_amount": "8"}],
    }
    assert sydney_client.post("/events", json=payload).status_code == 422


def test_an_actual_without_an_estimate_is_measured_against_zero(sydney_client: Any) -> None:
    eid = _create(sydney_client, ONE_OFF)  # estimates energy only
    _put(sydney_client, eid, ONE_OFF_START, money="30")

    [occurrence] = sydney_client.get(
        "/events/occurrences",
        params={"start": "2026-03-01T00:00:00Z", "end": "2026-03-31T00:00:00Z"},
    ).json()
    money = next(c for c in occurrence["costs"] if c["resource_key"] == "money")
    assert Decimal(money["estimated_amount"]) == 0
    assert Decimal(money["actual_amount"]) == Decimal("30")
    week = _weeks(sydney_client)["2026-03-02"]
    assert Decimal(week["variance"]["money"]) == Decimal("30")
    assert week["variance"]["energy"] is None


def test_a_one_off_events_actuals_follow_its_new_start(sydney_client: Any) -> None:
    eid = _create(sydney_client, ONE_OFF)
    _put(sydney_client, eid, ONE_OFF_START, energy="3")

    moved = sydney_client.put(
        f"/events/{eid}",
        json={
            **ONE_OFF,
            "start_at": "2026-03-05T10:00:00+11:00",
            "end_at": "2026-03-05T12:00:00+11:00",
        },
    )

    assert moved.status_code == 200
    assert _logged(_get(sydney_client, eid, "2026-03-04T23:00:00Z")) == {"energy": Decimal("3")}
    assert _get(sydney_client, eid, ONE_OFF_START).status_code == 422


def test_a_zone_change_moves_series_actuals_with_the_occurrences(sydney_client: Any) -> None:
    """A UTC-anchored series moved to Sydney time: 22:00 UTC becomes 23:00 UTC after 5 Apr."""
    utc_series = {
        **SERIES,
        "start_at": "2026-03-29T22:00:00Z",
        "end_at": "2026-03-29T22:30:00Z",
        "rrule": "FREQ=WEEKLY;COUNT=3",
        "tz": "UTC",
    }
    eid = _create(sydney_client, utc_series)
    _put(sydney_client, eid, "2026-04-12T22:00:00Z", energy="4")

    resp = sydney_client.put(f"/events/{eid}", json={**utc_series, "tz": "Australia/Sydney"})

    assert resp.status_code == 200
    assert _logged(_get(sydney_client, eid, APR_13)) == {"energy": Decimal("4")}
    assert Decimal(_weeks(sydney_client)["2026-04-13"]["actual"]["energy"]) == Decimal("4")


def test_moving_a_series_start_shifts_its_actuals_with_it(sydney_client: Any, db: Any) -> None:
    """Task 3.5: a start move (same rule) carries the actuals onto the new occurrences."""
    eid = _create(sydney_client, SERIES)
    _put(sydney_client, eid, MAR_16, energy="4")

    # Move the whole series one hour later (same Mondays, 10:00 local).
    sydney_client.put(
        f"/events/{eid}",
        json={
            **SERIES,
            "start_at": "2026-03-02T10:00:00+11:00",
            "end_at": "2026-03-02T10:30:00+11:00",
        },
    )

    mar_16_10am = "2026-03-15T23:00:00Z"  # Mon 16 Mar 10:00 AEDT
    # The actual followed its occurrence to the new 10:00 slot and still counts.
    assert _logged(_get(sydney_client, eid, mar_16_10am)) == {"energy": Decimal("4")}
    counted = {k: v for k, v in _weeks(sydney_client).items() if v["actual"]["energy"] is not None}
    assert {k: Decimal(v["actual"]["energy"]) for k, v in counted.items()} == {
        "2026-03-16": Decimal("4")
    }
    assert _stored(db) == 1
    # The old 09:00 instant is no longer a live occurrence.
    assert _get(sydney_client, eid, MAR_16).status_code == 422


def test_deleting_an_event_deletes_its_actuals(sydney_client: Any, db: Any) -> None:
    eid = _create(sydney_client, SERIES)
    _put(sydney_client, eid, MAR_16, energy="4")
    assert _stored(db) == 1

    assert sydney_client.delete(f"/events/{eid}").status_code == 204

    assert _stored(db) == 0
