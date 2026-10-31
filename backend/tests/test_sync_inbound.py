"""Inbound sync tests (_pull). Fake provider, no network."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.calendar_connection import CalendarConnection
from app.models.event import Event
from app.models.occurrence_actual import OccurrenceActual
from app.models.synced_event import SyncedEvent
from app.models.user import User
from app.schemas.occurrence_actual import OccurrenceActualsIn
from app.services.occurrence_actuals import set_occurrence_actuals
from app.services.providers.base import ChangeSet, ExternalEvent
from app.services.sync import DirectionResult, _pull

START = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
END = datetime(2026, 10, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    import app.services.crypto as crypto

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )


class _FakeProvider:
    """Returns preset ChangeSets on successive list_changes calls."""

    def __init__(self, change_sets: list[ChangeSet]):
        self._queue = list(change_sets)
        self.calls = 0

    def list_changes(self, *, refresh_token, calendar_id, sync_token) -> ChangeSet:
        self.calls += 1
        if self._queue:
            return self._queue.pop(0)
        return ChangeSet(events=[], next_sync_token=sync_token)


def _ext(uid: str, *, title="Ext", updated=None, deleted=False, rrule=None, exdates=None):
    return ExternalEvent(
        external_uid=uid,
        title=title,
        description=None,
        start_at=START,
        end_at=END,
        all_day=False,
        tz="UTC",
        rrule=rrule,
        exdates=exdates,
        updated_at=updated or datetime(2026, 9, 20, tzinfo=UTC),
        deleted=deleted,
    )


def _connection(db) -> CalendarConnection:
    from app.services.crypto import encrypt_token

    user = User(email=f"u-{uuid.uuid4().hex}@example.com", hashed_password="x")
    db.add(user)
    db.flush()
    conn = CalendarConnection(
        user_id=user.id,
        provider="google",
        external_account="u@gmail.com",
        calendar_id="primary",
        encrypted_refresh_token=encrypt_token("1//refresh"),
    )
    db.add(conn)
    db.flush()
    return conn


def _events(db, user_id):
    return db.scalars(select(Event).where(Event.user_id == user_id)).all()


# --- create ----------------------------------------------------------------


def test_new_external_event_creates_local_and_mapping(db) -> None:
    conn = _connection(db)
    provider = _FakeProvider(
        [ChangeSet(events=[_ext("g-1", title="Meeting")], next_sync_token="t1")]
    )
    result = DirectionResult()

    token = _pull(db, provider, conn, result)

    assert token == "t1"
    assert result.created == 1
    events = _events(db, conn.user_id)
    assert len(events) == 1
    assert events[0].title == "Meeting"
    # No costs imported.
    assert events[0].costs == []
    mapping = db.scalars(select(SyncedEvent)).one()
    assert mapping.external_uid == "g-1"
    assert mapping.origin == "external"
    assert mapping.event_id == events[0].id


def test_recurring_external_event_maps_rrule(db) -> None:
    conn = _connection(db)
    provider = _FakeProvider(
        [ChangeSet(events=[_ext("g-r", rrule="FREQ=WEEKLY;BYDAY=MO")], next_sync_token="t")]
    )
    _pull(db, provider, conn, DirectionResult())
    ev = db.scalars(select(Event)).one()
    assert ev.rrule == "FREQ=WEEKLY;BYDAY=MO"


# --- update ----------------------------------------------------------------


def test_existing_mapping_updates_local_event(db) -> None:
    conn = _connection(db)
    # First sync creates it.
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[_ext("g-1", title="Old")], next_sync_token="t1")]),
        conn,
        DirectionResult(),
    )
    # Second sync updates the same external uid with a newer external timestamp.
    result = DirectionResult()
    newer = datetime(2026, 9, 25, tzinfo=UTC)
    _pull(
        db,
        _FakeProvider(
            [ChangeSet(events=[_ext("g-1", title="New", updated=newer)], next_sync_token="t2")]
        ),
        conn,
        result,
    )
    assert result.updated == 1
    assert result.created == 0
    events = _events(db, conn.user_id)
    assert len(events) == 1  # updated in place, not duplicated
    assert events[0].title == "New"


def test_moved_one_off_event_keeps_its_actuals(db) -> None:
    """A one-off event's actual is keyed by its start, so it follows a provider-side move."""
    conn = _connection(db)
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="t1")]),
        conn,
        DirectionResult(),
    )
    event = _events(db, conn.user_id)[0]
    set_occurrence_actuals(
        db,
        event,
        OccurrenceActualsIn(
            occurrence_start=START, actuals=[{"resource_key": "money", "actual_amount": "12"}]
        ),
    )
    moved = replace(
        _ext("g-1", updated=datetime(2026, 9, 25, tzinfo=UTC)),
        start_at=START + timedelta(days=2),
        end_at=END + timedelta(days=2),
    )

    _pull(
        db,
        _FakeProvider([ChangeSet(events=[moved], next_sync_token="t2")]),
        conn,
        DirectionResult(),
    )

    [actual] = db.scalars(select(OccurrenceActual)).all()
    assert actual.occurrence_start == START + timedelta(days=2)
    assert actual.actual_amount == Decimal("12")


# --- validation / skip -----------------------------------------------------


def test_bad_rrule_skipped_with_reason(db) -> None:
    conn = _connection(db)
    result = DirectionResult()
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[_ext("g-bad", rrule="NOT A RULE")], next_sync_token="t")]),
        conn,
        result,
    )
    assert result.created == 0
    assert result.skipped == 1
    assert result.errors[0][0] == "g-bad"
    assert "rrule" in result.errors[0][1].lower()
    assert _events(db, conn.user_id) == []


def test_external_zone_is_kept_only_when_valid(db) -> None:
    """The zone anchors recurrence expansion, so an unknown one is stored as UTC."""
    conn = _connection(db)
    sydney = _ext("g-syd", title="Sydney")
    sydney.tz = "Australia/Sydney"
    bogus = _ext("g-bogus", title="Bogus")
    bogus.tz = "Mars/Olympus_Mons"
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[sydney, bogus], next_sync_token="t")]),
        conn,
        DirectionResult(),
    )
    zones = {e.title: e.tz for e in _events(db, conn.user_id)}
    assert zones == {"Sydney": "Australia/Sydney", "Bogus": "UTC"}


def test_end_before_start_skipped(db) -> None:
    conn = _connection(db)
    bad = _ext("g-x")
    bad.end_at = START - timedelta(hours=1)
    result = DirectionResult()
    _pull(db, _FakeProvider([ChangeSet(events=[bad], next_sync_token="t")]), conn, result)
    assert result.skipped == 1
    assert _events(db, conn.user_id) == []


def test_one_bad_item_does_not_abort_the_run(db) -> None:
    conn = _connection(db)
    good = _ext("g-ok", title="Good")
    bad = _ext("g-bad", rrule="NOPE")
    result = DirectionResult()
    _pull(db, _FakeProvider([ChangeSet(events=[bad, good], next_sync_token="t")]), conn, result)
    assert result.created == 1
    assert result.skipped == 1
    titles = {e.title for e in _events(db, conn.user_id)}
    assert titles == {"Good"}


# --- delete ----------------------------------------------------------------


def test_external_delete_removes_local_event(db) -> None:
    conn = _connection(db)
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="t1")]),
        conn,
        DirectionResult(),
    )
    assert len(_events(db, conn.user_id)) == 1

    result = DirectionResult()
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[_ext("g-1", deleted=True)], next_sync_token="t2")]),
        conn,
        result,
    )
    assert result.deleted == 1
    assert _events(db, conn.user_id) == []
    assert db.scalars(select(SyncedEvent)).all() == []


def test_delete_of_unknown_external_is_noop(db) -> None:
    conn = _connection(db)
    result = DirectionResult()
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[_ext("never-seen", deleted=True)], next_sync_token="t")]),
        conn,
        result,
    )
    assert result.deleted == 0
    assert _events(db, conn.user_id) == []


# --- idempotency -----------------------------------------------------------


def test_second_run_with_no_changes_is_zero_net(db) -> None:
    conn = _connection(db)
    _pull(
        db,
        _FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="t1")]),
        conn,
        DirectionResult(),
    )
    # Empty change set on the next run.
    result = DirectionResult()
    _pull(db, _FakeProvider([ChangeSet(events=[], next_sync_token="t2")]), conn, result)
    assert (result.created, result.updated, result.deleted, result.skipped) == (0, 0, 0, 0)
    assert len(_events(db, conn.user_id)) == 1
