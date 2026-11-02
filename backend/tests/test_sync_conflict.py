"""Conflict-resolution and orchestration tests. Fake provider, no network."""

import uuid
from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.calendar_connection import CalendarConnection
from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.models.user import User
from app.services.providers.base import (
    ChangeSet,
    ExternalEvent,
    ProviderError,
    TokenRevokedError,
)
from app.services.sync import ReconnectRequiredError, SyncError, sync_connection

START = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
END = datetime(2026, 10, 1, 10, 0, tzinfo=UTC)
T_OLD = datetime(2026, 9, 20, tzinfo=UTC)
T_MID = datetime(2026, 9, 25, tzinfo=UTC)
T_NEW = datetime(2026, 9, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    import app.services.crypto as crypto

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )


@pytest.fixture(autouse=True)
def _outbound_enabled(monkeypatch):
    """These tests cover two-way conflict handling, so outbound sync is on."""
    from app.config import settings

    monkeypatch.setattr(settings, "sync_outbound_enabled", True)


class _FakeProvider:
    """Serves inbound change sets and records outbound calls."""

    def __init__(
        self, change_sets=None, *, fail_list=False, fail_upsert=False, revoke_upsert=False
    ):
        self._queue = list(change_sets or [])
        self.upserts: list[tuple[str | None, str]] = []
        self.deletes: list[str] = []
        self._n = 0
        self._fail_list = fail_list
        self._fail_upsert = fail_upsert
        self._revoke_upsert = revoke_upsert

    def list_changes(self, *, refresh_token, calendar_id, sync_token) -> ChangeSet:
        if self._fail_list:
            raise ProviderError("list failed")
        if self._queue:
            return self._queue.pop(0)
        return ChangeSet(events=[], next_sync_token=sync_token)

    def upsert_event(self, *, refresh_token, calendar_id, external_uid, event) -> str:
        if self._revoke_upsert:
            raise TokenRevokedError("credential dead", status=401)
        if self._fail_upsert:
            raise ProviderError("upsert failed")
        self.upserts.append((external_uid, event.title))
        if external_uid:
            return external_uid
        self._n += 1
        return f"ext-{self._n}"

    def delete_event(self, *, refresh_token, calendar_id, external_uid) -> None:
        self.deletes.append(external_uid)


def _ext(uid, *, title="Ext", updated=T_MID, deleted=False):
    return ExternalEvent(
        external_uid=uid,
        title=title,
        description=None,
        start_at=START,
        end_at=END,
        all_day=False,
        tz="UTC",
        rrule=None,
        exdates=None,
        updated_at=updated,
        deleted=deleted,
    )


def _conn(db) -> CalendarConnection:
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
        # Conflict tests push new/edited local events; opt in to copying existing ones.
        push_existing=True,
    )
    db.add(conn)
    db.flush()
    return conn


def _mapped_event(db, conn, *, title, ext_uid, local_wm, ext_wm, origin="external"):
    """Create a local event + mapping with explicit watermarks for conflict setup."""
    ev = Event(user_id=conn.user_id, title=title, start_at=START, end_at=END)
    db.add(ev)
    db.flush()
    mapping = SyncedEvent(
        connection_id=conn.id,
        event_id=ev.id,
        external_uid=ext_uid,
        local_updated_at=local_wm,
        external_updated_at=ext_wm,
        origin=origin,
    )
    db.add(mapping)
    db.flush()
    return ev, mapping


def _set_local_updated(db, ev, when):
    ev.updated_at = when
    db.flush()


# --- both changed, external newer -> external wins -------------------------


def test_both_changed_external_newer_external_wins(db) -> None:
    conn = _conn(db)
    ev, mapping = _mapped_event(
        db, conn, title="LocalEdit", ext_uid="g-1", local_wm=T_OLD, ext_wm=T_OLD
    )
    _set_local_updated(db, ev, T_MID)  # local changed since T_OLD
    provider = _FakeProvider(
        [ChangeSet(events=[_ext("g-1", title="ExternalEdit", updated=T_NEW)], next_sync_token="t")]
    )

    summary = sync_connection(db, conn.user_id, conn, provider)

    assert summary.inbound.updated == 1
    db.refresh(ev)
    assert ev.title == "ExternalEdit"  # external overwrote local
    # External won, so nothing pushed back out.
    assert provider.upserts == []


# --- both changed, local newer -> local wins -------------------------------


def test_both_changed_local_newer_local_wins(db) -> None:
    conn = _conn(db)
    ev, mapping = _mapped_event(
        db, conn, title="LocalEdit", ext_uid="g-1", local_wm=T_OLD, ext_wm=T_OLD
    )
    _set_local_updated(db, ev, T_NEW)  # local is the newer edit
    provider = _FakeProvider(
        [ChangeSet(events=[_ext("g-1", title="ExternalEdit", updated=T_MID)], next_sync_token="t")]
    )

    summary = sync_connection(db, conn.user_id, conn, provider)

    db.refresh(ev)
    assert ev.title == "LocalEdit"  # local preserved
    assert summary.inbound.skipped == 1  # inbound deferred to local
    # Local won, so it is pushed outbound to the existing external id.
    assert provider.upserts == [("g-1", "LocalEdit")]
    assert summary.outbound.updated == 1


# --- both changed, equal timestamps -> external wins (tie-break) -----------


def test_both_changed_tie_external_wins(db) -> None:
    conn = _conn(db)
    ev, mapping = _mapped_event(
        db, conn, title="LocalEdit", ext_uid="g-1", local_wm=T_OLD, ext_wm=T_OLD
    )
    _set_local_updated(db, ev, T_NEW)
    provider = _FakeProvider(
        [ChangeSet(events=[_ext("g-1", title="ExternalEdit", updated=T_NEW)], next_sync_token="t")]
    )

    sync_connection(db, conn.user_id, conn, provider)

    db.refresh(ev)
    assert ev.title == "ExternalEdit"  # tie resolves to external
    assert provider.upserts == []


# --- delete vs edit -> edit survives ---------------------------------------


def test_local_delete_vs_external_edit_edit_survives(db) -> None:
    conn = _conn(db)
    ev, mapping = _mapped_event(
        db, conn, title="Doomed", ext_uid="g-1", local_wm=T_OLD, ext_wm=T_OLD
    )
    # Local deletes the event (tombstones the mapping).
    db.delete(ev)
    db.flush()
    # External edited the same event.
    provider = _FakeProvider(
        [ChangeSet(events=[_ext("g-1", title="ExternalEdit", updated=T_NEW)], next_sync_token="t")]
    )

    sync_connection(db, conn.user_id, conn, provider)

    # The external edit wins over the local delete: event is recreated.
    events = db.scalars(select(Event).where(Event.user_id == conn.user_id)).all()
    assert len(events) == 1
    assert events[0].title == "ExternalEdit"
    # And it wasn't deleted externally.
    assert provider.deletes == []


# --- token advancement -----------------------------------------------------


def test_token_and_last_synced_advance_on_success(db) -> None:
    conn = _conn(db)
    assert conn.sync_token is None
    provider = _FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="tok-123")])

    sync_connection(db, conn.user_id, conn, provider)

    db.refresh(conn)
    assert conn.sync_token == "tok-123"
    assert conn.last_synced_at is not None


def test_token_not_advanced_when_inbound_fails(db) -> None:
    conn = _conn(db)
    conn.sync_token = "old-token"
    db.flush()
    provider = _FakeProvider(fail_list=True)

    with pytest.raises(SyncError):
        sync_connection(db, conn.user_id, conn, provider)

    # The token assignment happens only after both passes succeed, so a failed
    # run never advances it past the original value.
    assert conn.sync_token == "old-token"


def test_token_not_advanced_when_outbound_credential_fails(db) -> None:
    """A credential failure during push aborts the run, so the cursor stays put (2.5)."""
    conn = _conn(db)
    conn.sync_token = "old-token"
    db.flush()
    # A new local event will be pushed outbound; make that push hit a dead credential.
    ev = Event(user_id=conn.user_id, title="New", start_at=START, end_at=END)
    db.add(ev)
    db.flush()
    provider = _FakeProvider([ChangeSet(events=[], next_sync_token="tok-new")], revoke_upsert=True)

    with pytest.raises(ReconnectRequiredError):
        sync_connection(db, conn.user_id, conn, provider)

    # Never advanced to "tok-new": the assignment is gated behind full success.
    assert conn.sync_token == "old-token"


def test_token_advances_when_one_outbound_event_is_skipped(db) -> None:
    """A single bad (non-credential) push is skipped, not aborted, so the run commits (2.5)."""
    conn = _conn(db)
    conn.sync_token = "old-token"
    db.flush()
    ev = Event(user_id=conn.user_id, title="New", start_at=START, end_at=END)
    db.add(ev)
    db.flush()
    provider = _FakeProvider([ChangeSet(events=[], next_sync_token="tok-new")], fail_upsert=True)

    summary = sync_connection(db, conn.user_id, conn, provider)

    # The bad event is a named skip, and the run still committed and advanced the cursor.
    assert summary.outbound.skipped == 1
    assert summary.outbound.errors == [("New", "couldn't be saved to the calendar")]
    assert conn.sync_token == "tok-new"


def test_sync_rejects_foreign_connection(db) -> None:
    conn = _conn(db)
    provider = _FakeProvider()
    with pytest.raises(SyncError):
        sync_connection(db, uuid.uuid4(), conn, provider)
