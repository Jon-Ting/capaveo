"""Outbound sync tests (_push). Fake provider records calls; no network."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.calendar_connection import CalendarConnection
from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.models.user import User
from app.services.sync import DirectionResult, _push

START = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
END = datetime(2026, 10, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    import app.services.crypto as crypto

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )


class _RecordingProvider:
    """Records upsert/delete calls; hands out incrementing external ids."""

    def __init__(self):
        self.upserts: list[tuple[str | None, str]] = []  # (external_uid, title)
        self.deletes: list[str] = []
        self._n = 0

    def upsert_event(self, *, refresh_token, calendar_id, external_uid, event) -> str:
        self.upserts.append((external_uid, event.title))
        if external_uid:
            return external_uid
        self._n += 1
        return f"ext-{self._n}"

    def delete_event(self, *, refresh_token, calendar_id, external_uid) -> None:
        self.deletes.append(external_uid)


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
        # These tests exercise the push itself, so opt in to copying existing events.
        push_existing=True,
    )
    db.add(conn)
    db.flush()
    return conn


def _event(db, user_id, title="Local", rrule=None) -> Event:
    ev = Event(user_id=user_id, title=title, start_at=START, end_at=END, rrule=rrule)
    db.add(ev)
    db.flush()
    return ev


# --- create ----------------------------------------------------------------


def test_local_event_pushed_and_mapped(db) -> None:
    conn = _connection(db)
    _event(db, conn.user_id, title="Dentist")
    provider = _RecordingProvider()
    result = DirectionResult()

    _push(db, provider, conn, result)

    assert result.created == 1
    assert provider.upserts == [(None, "Dentist")]  # created (no external id yet)
    mapping = db.scalars(select(SyncedEvent)).one()
    assert mapping.origin == "local"
    assert mapping.external_uid == "ext-1"


def test_recurring_local_event_carries_rrule(db) -> None:
    conn = _connection(db)
    _event(db, conn.user_id, title="Weekly", rrule="FREQ=WEEKLY;BYDAY=MO")
    provider = _RecordingProvider()

    captured = {}
    orig = provider.upsert_event

    def spy(**kwargs):
        captured["rrule"] = kwargs["event"].rrule
        return orig(**kwargs)

    provider.upsert_event = spy  # type: ignore[method-assign]
    _push(db, provider, conn, DirectionResult())
    assert captured["rrule"] == "FREQ=WEEKLY;BYDAY=MO"


# --- idempotency / update --------------------------------------------------


def test_second_push_with_no_changes_is_zero_net(db) -> None:
    conn = _connection(db)
    _event(db, conn.user_id)
    _push(db, _RecordingProvider(), conn, DirectionResult())

    result = DirectionResult()
    provider = _RecordingProvider()
    _push(db, provider, conn, result)
    assert (result.created, result.updated, result.deleted) == (0, 0, 0)
    assert provider.upserts == []  # nothing re-pushed


def test_local_update_is_pushed_as_update(db) -> None:
    conn = _connection(db)
    ev = _event(db, conn.user_id, title="Before")
    _push(db, _RecordingProvider(), conn, DirectionResult())
    mapping = db.scalars(select(SyncedEvent)).one()
    original_uid = mapping.external_uid

    # Mutate the event so updated_at advances past the watermark.
    ev.title = "After"
    ev.updated_at = datetime.now(UTC) + timedelta(minutes=5)
    db.flush()

    result = DirectionResult()
    provider = _RecordingProvider()
    _push(db, provider, conn, result)
    assert result.updated == 1
    assert result.created == 0
    # Updated against the existing external id (PATCH), not a new create.
    assert provider.upserts == [(original_uid, "After")]


def test_not_organizer_event_is_skipped_not_aborted(db) -> None:
    """A NotOrganizerError skips that event and records it, without aborting the run."""
    from app.services.providers.base import NotOrganizerError

    conn = _connection(db)
    ev = _event(db, conn.user_id, title="Shared")
    _push(db, _RecordingProvider(), conn, DirectionResult())
    mapping = db.scalars(select(SyncedEvent)).one()

    # Local edit so the event is eligible to push again.
    ev.title = "Shared (edited)"
    ev.updated_at = datetime.now(UTC) + timedelta(minutes=5)
    db.flush()

    class _NotOrganizerProvider(_RecordingProvider):
        def upsert_event(self, *, refresh_token, calendar_id, external_uid, event) -> str:
            raise NotOrganizerError("user is not the organizer of this event")

    result = DirectionResult()
    _push(db, _NotOrganizerProvider(), conn, result)

    assert (result.created, result.updated, result.deleted) == (0, 0, 0)
    assert result.skipped == 1
    # The skipped event is named by its (edited) title, not its opaque id.
    assert result.errors == [
        ("Shared (edited)", "skipped: you are not the organizer of this event")
    ]
    # The mapping is left untouched so a later sync can retry.
    assert db.scalars(select(SyncedEvent)).one().id == mapping.id


# --- delete ----------------------------------------------------------------


def test_local_delete_removes_external_and_mapping(db) -> None:
    conn = _connection(db)
    ev = _event(db, conn.user_id)
    _push(db, _RecordingProvider(), conn, DirectionResult())
    mapping = db.scalars(select(SyncedEvent)).one()
    ext_uid = mapping.external_uid

    db.delete(ev)
    db.flush()

    result = DirectionResult()
    provider = _RecordingProvider()
    _push(db, provider, conn, result)
    assert result.deleted == 1
    assert provider.deletes == [ext_uid]
    assert db.scalars(select(SyncedEvent)).all() == []


# --- isolation -------------------------------------------------------------


def test_external_origin_events_not_pushed_back(db) -> None:
    """Events pulled in from the provider must not be echoed outbound."""
    conn = _connection(db)
    ev = _event(db, conn.user_id, title="Pulled")
    db.add(
        SyncedEvent(
            connection_id=conn.id,
            event_id=ev.id,
            external_uid="g-remote",
            origin="external",
            local_updated_at=ev.updated_at,
        )
    )
    db.flush()

    provider = _RecordingProvider()
    result = DirectionResult()
    _push(db, provider, conn, result)
    assert provider.upserts == []
    assert (result.created, result.updated) == (0, 0)


def test_unmapped_event_not_pushed_when_push_existing_off(db) -> None:
    """A pre-existing local event is left alone unless the user opted to copy it."""
    conn = _connection(db)
    conn.push_existing = False
    db.flush()
    ev = _event(db, conn.user_id, title="Private")

    provider = _RecordingProvider()
    result = DirectionResult()
    _push(db, provider, conn, result)

    assert provider.upserts == []
    assert result.created == 0
    assert result.skipped == 1
    assert result.errors == [(str(ev.id), "skipped: existing event not copied to the calendar")]
    assert db.scalars(select(SyncedEvent)).all() == []  # not mapped/seeded


def test_unmapped_event_pushed_when_push_existing_on(db) -> None:
    """With the opt-in on, a pre-existing event is copied to the calendar on first push."""
    conn = _connection(db)  # push_existing=True
    _event(db, conn.user_id, title="Copied")

    provider = _RecordingProvider()
    result = DirectionResult()
    _push(db, provider, conn, result)

    assert provider.upserts == [(None, "Copied")]
    assert result.created == 1


def test_mapped_edit_still_pushed_when_push_existing_off(db) -> None:
    """push_existing only gates the first push; an already-synced edit still goes out."""
    conn = _connection(db)  # seed the mapping with the flag on
    ev = _event(db, conn.user_id, title="Before")
    _push(db, _RecordingProvider(), conn, DirectionResult())
    mapping = db.scalars(select(SyncedEvent)).one()

    # Now turn the opt-in off and edit the already-mapped event.
    conn.push_existing = False
    ev.title = "After"
    ev.updated_at = datetime.now(UTC) + timedelta(minutes=5)
    db.flush()

    result = DirectionResult()
    provider = _RecordingProvider()
    _push(db, provider, conn, result)
    assert result.updated == 1
    assert provider.upserts == [(mapping.external_uid, "After")]


def test_import_from_another_connection_is_not_pushed(db) -> None:
    """A second connected account must never receive the first account's imported events."""
    conn_a = _connection(db)
    # Connection B for the same user, opted in to copy existing events.
    conn_b = CalendarConnection(
        user_id=conn_a.user_id,
        provider="google",
        external_account="second@gmail.com",
        calendar_id="primary",
        encrypted_refresh_token=conn_a.encrypted_refresh_token,
        push_existing=True,
    )
    db.add(conn_b)
    db.flush()

    # An event imported through connection A.
    imported = _event(db, conn_a.user_id, title="From A")
    db.add(
        SyncedEvent(
            connection_id=conn_a.id,
            event_id=imported.id,
            external_uid="g-from-a",
            origin="external",
            local_updated_at=imported.updated_at,
        )
    )
    db.flush()

    # Pushing connection B must skip A's import rather than copying it across.
    provider = _RecordingProvider()
    result = DirectionResult()
    _push(db, provider, conn_b, result)

    assert provider.upserts == []
    assert result.created == 0
    assert result.skipped == 1
    assert result.errors == [(str(imported.id), "skipped: event belongs to another connection")]


def test_own_import_edit_still_pushes_back_to_its_connection(db) -> None:
    """An edit of an event imported through *this* connection still pushes back to it."""
    conn = _connection(db)
    imported = _event(db, conn.user_id, title="Mine (imported)")
    db.add(
        SyncedEvent(
            connection_id=conn.id,
            event_id=imported.id,
            external_uid="g-own",
            origin="external",
            local_updated_at=imported.updated_at - timedelta(minutes=5),
        )
    )
    db.flush()

    provider = _RecordingProvider()
    result = DirectionResult()
    _push(db, provider, conn, result)

    assert provider.upserts == [("g-own", "Mine (imported)")]
    assert result.updated == 1


def test_push_only_touches_connection_user_events(db) -> None:
    conn = _connection(db)
    other = User(email=f"other-{uuid.uuid4().hex}@example.com", hashed_password="x")
    db.add(other)
    db.flush()
    _event(db, other.id, title="NotYours")

    provider = _RecordingProvider()
    _push(db, provider, conn, DirectionResult())
    assert provider.upserts == []  # other user's event never pushed
