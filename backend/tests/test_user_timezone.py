"""Setting the user's zone: the one-off re-anchoring of events created before zones existed."""

import uuid
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.models.calendar_connection import CalendarConnection
from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.models.user import User

SYDNEY = ZoneInfo("Australia/Sydney")


def _owner(db: Any) -> User:
    return db.scalars(select(User).where(User.email == "owner@example.com")).one()


def _mk_event(client: Any, title: str, **fields: Any) -> str:
    payload = {
        "title": title,
        "start_at": "2026-09-28T09:00:00+10:00",  # Monday 09:00 AEST = Sunday 23:00 UTC
        "end_at": "2026-09-28T10:00:00+10:00",
        **fields,
    }
    resp = client.post("/events", json=payload)
    assert resp.status_code == 201
    return resp.json()["id"]


def _zones(db: Any) -> dict[str, str]:
    db.expire_all()
    return {e.title: e.tz for e in db.scalars(select(Event))}


@pytest.fixture
def legacy_client(auth_client: Any, db: Any) -> Any:
    """The owner as an account that existed before zones were stored."""
    _owner(db).tz_backfill_pending = True
    db.commit()
    return auth_client


def _link_to_calendar(db: Any, event_id: str) -> None:
    owner = _owner(db)
    conn = CalendarConnection(
        user_id=owner.id,
        provider="google",
        external_account="owner@gmail.com",
        calendar_id="primary",
        encrypted_refresh_token=b"not-a-real-token",
    )
    db.add(conn)
    db.flush()
    db.add(SyncedEvent(connection_id=conn.id, event_id=uuid.UUID(event_id), external_uid="g-1"))
    db.commit()


def test_first_real_zone_reanchors_only_legacy_utc_events(legacy_client: Any, db: Any) -> None:
    """Form-created UTC events move to the new zone; synced, all-day and zoned ones don't."""
    _mk_event(legacy_client, "one-off")
    _mk_event(legacy_client, "chicago", tz="America/Chicago")
    _mk_event(
        legacy_client,
        "all-day",
        start_at="2026-12-21T00:00:00+00:00",
        end_at="2026-12-24T00:00:00+00:00",
        all_day=True,
    )
    _link_to_calendar(db, _mk_event(legacy_client, "synced"))

    resp = legacy_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})

    assert resp.status_code == 200
    assert _zones(db) == {
        "one-off": "Australia/Sydney",
        "chicago": "America/Chicago",
        "all-day": "UTC",
        "synced": "UTC",
    }
    assert _owner(db).tz_backfill_pending is False


def test_reanchored_series_keeps_local_time_and_its_cancelled_date(
    legacy_client: Any,
) -> None:
    """A UTC-anchored weekly series moves to 09:00 local and stays cancelled on 12 Oct."""
    eid = _mk_event(legacy_client, "standup", rrule="FREQ=WEEKLY;COUNT=4")
    # While anchored in UTC, the 12 Oct occurrence sits at 23:00 UTC (10:00 AEDT).
    cancel = legacy_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-10-11T23:00:00+00:00"},
    )
    assert cancel.status_code == 200

    legacy_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})

    occ = legacy_client.get(
        "/events/occurrences",
        params={"start": "2026-09-27T00:00:00+00:00", "end": "2026-10-31T00:00:00+00:00"},
    ).json()
    local = [datetime.fromisoformat(o["start_at"]).astimezone(SYDNEY) for o in occ]
    assert [d.strftime("%d %b %H:%M") for d in local] == [
        "28 Sep 09:00",
        "05 Oct 09:00",
        "19 Oct 09:00",
    ]


def test_reanchored_series_keeps_its_logged_actuals(legacy_client: Any) -> None:
    """An actual on the 12 Oct occurrence (23:00 UTC) moves with it to 09:00 AEDT (22:00 UTC)."""
    eid = _mk_event(legacy_client, "standup", rrule="FREQ=WEEKLY;COUNT=4")
    logged = legacy_client.put(
        f"/events/{eid}/actuals",
        json={
            "occurrence_start": "2026-10-11T23:00:00+00:00",
            "actuals": [{"resource_key": "energy", "actual_amount": "4"}],
        },
    )
    assert logged.status_code == 200

    legacy_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})

    actuals = legacy_client.get(
        f"/events/{eid}/actuals", params={"occurrence_start": "2026-10-11T22:00:00+00:00"}
    )
    assert actuals.status_code == 200
    assert actuals.json()["actuals"] == [{"resource_key": "energy", "actual_amount": "4.00"}]


def test_choosing_utc_keeps_the_fix_for_a_later_real_zone(legacy_client: Any, db: Any) -> None:
    _mk_event(legacy_client, "one-off")
    legacy_client.patch("/auth/me", json={"timezone": "UTC"})
    assert _zones(db) == {"one-off": "UTC"}
    assert _owner(db).tz_backfill_pending is True

    legacy_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    assert _zones(db) == {"one-off": "Australia/Sydney"}


def test_the_fix_runs_only_once(legacy_client: Any, db: Any) -> None:
    legacy_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    _mk_event(legacy_client, "deliberately UTC", tz="UTC")

    legacy_client.patch("/auth/me", json={"timezone": "America/Chicago"})

    assert _zones(db) == {"deliberately UTC": "UTC"}


def test_new_accounts_never_reanchor_events(auth_client: Any, db: Any) -> None:
    """Accounts created after zones existed have no legacy events to move."""
    _mk_event(auth_client, "deliberately UTC", tz="UTC")
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    assert _zones(db) == {"deliberately UTC": "UTC"}


def test_reanchoring_is_scoped_to_the_current_user(legacy_client: Any, db: Any) -> None:
    other = User(email="other@example.com", hashed_password="x", tz_backfill_pending=True)
    db.add(other)
    db.flush()
    db.add(
        Event(
            user_id=other.id,
            title="other user's event",
            start_at=datetime(2026, 9, 27, 23, tzinfo=UTC),
            end_at=datetime(2026, 9, 28, 0, tzinfo=UTC),
        )
    )
    db.commit()

    legacy_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})

    assert _zones(db) == {"other user's event": "UTC"}
