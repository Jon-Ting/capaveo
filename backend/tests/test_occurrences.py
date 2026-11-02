"""API tests for recurrence: create with rrule, occurrences, cancel."""

from datetime import datetime
from zoneinfo import ZoneInfo

WEEKLY_EVENT = {
    "title": "Standup",
    "start_at": "2026-01-05T09:00:00+00:00",  # Monday
    "end_at": "2026-01-05T09:30:00+00:00",
    "rrule": "FREQ=WEEKLY;BYDAY=MO",
    "costs": [{"resource_key": "energy", "estimated_amount": "1"}],
}


def test_create_recurring_event(auth_client) -> None:
    resp = auth_client.post("/events", json=WEEKLY_EVENT)
    assert resp.status_code == 201
    assert resp.json()["rrule"] == "FREQ=WEEKLY;BYDAY=MO"


def test_invalid_rrule_rejected(auth_client) -> None:
    payload = {**WEEKLY_EVENT, "rrule": "FREQ=NONSENSE;;;"}
    assert auth_client.post("/events", json=payload).status_code == 400


def test_occurrences_expands_recurring(auth_client) -> None:
    auth_client.post("/events", json=WEEKLY_EVENT)
    resp = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-01-01T00:00:00+00:00", "end": "2026-01-31T23:59:59+00:00"},
    )
    assert resp.status_code == 200
    occ = resp.json()
    assert [o["start_at"][:10] for o in occ] == [
        "2026-01-05",
        "2026-01-12",
        "2026-01-19",
        "2026-01-26",
    ]
    assert all(o["is_recurring"] for o in occ)
    assert all(o["duration_hours"] == 0.5 for o in occ)


def test_occurrences_includes_non_recurring(auth_client) -> None:
    auth_client.post(
        "/events",
        json={
            "title": "One-off",
            "start_at": "2026-01-15T10:00:00+00:00",
            "end_at": "2026-01-15T12:00:00+00:00",
        },
    )
    resp = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-01-01T00:00:00+00:00", "end": "2026-01-31T00:00:00+00:00"},
    )
    occ = resp.json()
    assert len(occ) == 1
    assert occ[0]["is_recurring"] is False


def test_cancel_single_occurrence(auth_client) -> None:
    eid = auth_client.post("/events", json=WEEKLY_EVENT).json()["id"]
    # Cancel the Jan 12 occurrence.
    cancel = auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-01-12T09:00:00+00:00"},
    )
    assert cancel.status_code == 200

    resp = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-01-01T00:00:00+00:00", "end": "2026-01-31T23:59:59+00:00"},
    )
    days = [o["start_at"][:10] for o in resp.json()]
    assert "2026-01-12" not in days
    assert days == ["2026-01-05", "2026-01-19", "2026-01-26"]


def test_cancel_on_non_recurring_rejected(auth_client) -> None:
    eid = auth_client.post(
        "/events",
        json={
            "title": "One-off",
            "start_at": "2026-01-15T10:00:00+00:00",
            "end_at": "2026-01-15T12:00:00+00:00",
        },
    ).json()["id"]
    resp = auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-01-15T10:00:00+00:00"},
    )
    assert resp.status_code == 400


def test_occurrences_bad_window_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-02-01T00:00:00+00:00", "end": "2026-01-01T00:00:00+00:00"},
    )
    assert resp.status_code == 400


def test_occurrences_require_auth(client) -> None:
    resp = client.get(
        "/events/occurrences",
        params={"start": "2026-01-01T00:00:00+00:00", "end": "2026-01-31T00:00:00+00:00"},
    )
    assert resp.status_code == 401


def test_updating_rrule_clears_exdates_once_confirmed(auth_client) -> None:
    eid = auth_client.post("/events", json=WEEKLY_EVENT).json()["id"]
    auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-01-12T09:00:00+00:00"},
    )
    updated = {**WEEKLY_EVENT, "rrule": "FREQ=DAILY;COUNT=2"}
    # A rule change has no clean mapping for the cancelled date, so it must be confirmed (3.5).
    assert auth_client.put(f"/events/{eid}", json=updated).status_code == 409
    # Confirmed: the stale exdates are cleared, so Jan 12 returns.
    auth_client.put(f"/events/{eid}?drop_series_edits=true", json=updated)
    resp = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-01-01T00:00:00+00:00", "end": "2026-01-31T00:00:00+00:00"},
    )
    # Daily count=2 from Jan 5 -> Jan 5, Jan 6.
    assert [o["start_at"][:10] for o in resp.json()] == ["2026-01-05", "2026-01-06"]


def test_occurrences_keep_local_time_across_dst(auth_client) -> None:
    """A weekly 09:00 Sydney series still starts at 09:00 local after DST starts."""
    auth_client.post(
        "/events",
        json={
            **WEEKLY_EVENT,
            "start_at": "2026-09-28T09:00:00+10:00",  # Monday, AEST
            "end_at": "2026-09-28T09:30:00+10:00",
            "tz": "Australia/Sydney",
        },
    )
    resp = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-09-27T00:00:00+00:00", "end": "2026-10-13T00:00:00+00:00"},
    )
    sydney = ZoneInfo("Australia/Sydney")
    local = [datetime.fromisoformat(o["start_at"]).astimezone(sydney) for o in resp.json()]
    assert [d.strftime("%a %d %b %H:%M") for d in local] == [
        "Mon 28 Sep 09:00",
        "Mon 05 Oct 09:00",
        "Mon 12 Oct 09:00",
    ]


def test_changing_the_zone_keeps_cancelled_dates(auth_client) -> None:
    """Moving a series to another zone moves its cancelled dates with its occurrences."""
    series = {
        **WEEKLY_EVENT,
        "start_at": "2026-09-27T23:00:00+00:00",  # Mon 28 Sep 09:00 in Sydney (AEST)
        "end_at": "2026-09-27T23:30:00+00:00",
        "rrule": "FREQ=WEEKLY;COUNT=4",
    }
    eid = auth_client.post("/events", json=series).json()["id"]  # the user's zone: UTC
    # Anchored in UTC, the 12 Oct occurrence is at 23:00 UTC (10:00 AEDT).
    auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-10-11T23:00:00+00:00"},
    )
    assert auth_client.put(f"/events/{eid}", json={**series, "tz": "Australia/Sydney"}).is_success

    resp = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-09-27T00:00:00+00:00", "end": "2026-10-31T00:00:00+00:00"},
    )
    sydney = ZoneInfo("Australia/Sydney")
    local = [datetime.fromisoformat(o["start_at"]).astimezone(sydney) for o in resp.json()]
    assert [d.strftime("%d %b %H:%M") for d in local] == [
        "28 Sep 09:00",
        "05 Oct 09:00",
        "19 Oct 09:00",
    ]
