"""Manual sync trigger endpoint tests. Fake provider via DI; no network."""

import uuid
from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.config import Settings, settings
from app.models.calendar_connection import (
    SYNC_STATUS_ERROR,
    SYNC_STATUS_OK,
    SYNC_STATUS_RECONNECT_REQUIRED,
    CalendarConnection,
)
from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.models.user import User
from app.routers.calendar_sync import get_google_provider
from app.services.providers.base import (
    ChangeSet,
    ExternalEvent,
    ProviderError,
    TokenRevokedError,
)

START = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)
END = datetime(2026, 10, 1, 10, 0, tzinfo=UTC)
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)
ZERO_COUNTS = {"created": 0, "updated": 0, "deleted": 0, "skipped": 0, "errors": []}


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    import app.services.crypto as crypto

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )


def _set_outbound(monkeypatch, enabled: bool) -> None:
    """Pin SYNC_OUTBOUND_ENABLED for one test, whatever the local .env says."""
    monkeypatch.setattr(settings, "sync_outbound_enabled", enabled)


class _FakeProvider:
    def __init__(self, change_sets=None, *, fail_list=False, revoked=False):
        self._queue = list(change_sets or [])
        self._fail_list = fail_list
        self._revoked = revoked
        self._n = 0
        # Every write the sync makes to the provider.
        self.upserts: list[tuple[str | None, str]] = []  # (external_uid, title)
        self.deletes: list[str] = []

    def list_changes(self, *, refresh_token, calendar_id, sync_token) -> ChangeSet:
        if self._revoked:
            raise TokenRevokedError("credential dead", status=400)
        if self._fail_list:
            raise ProviderError("boom")
        if self._queue:
            return self._queue.pop(0)
        return ChangeSet(events=[], next_sync_token=sync_token)

    def upsert_event(self, *, refresh_token, calendar_id, external_uid, event) -> str:
        self.upserts.append((external_uid, event.title))
        self._n += 1
        return external_uid or f"ext-{self._n}"

    def delete_event(self, *, refresh_token, calendar_id, external_uid) -> None:
        self.deletes.append(external_uid)


def _ext(uid, *, title="Ext"):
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
        updated_at=datetime(2026, 9, 20, tzinfo=UTC),
        deleted=False,
    )


def _use_provider(provider) -> None:
    from app.main import app

    app.dependency_overrides[get_google_provider] = lambda: provider


def _current_user(db) -> User:
    return db.scalars(select(User).where(User.email == "owner@example.com")).one()


def _connection(db, user_id) -> CalendarConnection:
    from app.services.crypto import encrypt_token

    conn = CalendarConnection(
        user_id=user_id,
        provider="google",
        external_account="u@gmail.com",
        calendar_id="primary",
        encrypted_refresh_token=encrypt_token("1//refresh"),
    )
    db.add(conn)
    db.commit()
    return conn


def test_sync_returns_summary_with_counts(auth_client, db) -> None:
    user = _current_user(db)
    conn = _connection(db, user.id)
    _use_provider(
        _FakeProvider([ChangeSet(events=[_ext("g-1"), _ext("g-2")], next_sync_token="t")])
    )

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    assert resp.status_code == 200
    body = resp.json()
    assert body["inbound"]["created"] == 2
    assert body["outbound"]["created"] == 0
    assert body["inbound"]["errors"] == []


def test_second_sync_no_changes_is_zero_net(auth_client, db) -> None:
    user = _current_user(db)
    conn = _connection(db, user.id)
    _use_provider(_FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="t1")]))
    auth_client.post(f"/sync/connections/{conn.id}/sync")

    # Second run: empty change set, no local changes.
    _use_provider(_FakeProvider([ChangeSet(events=[], next_sync_token="t2")]))
    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    body = resp.json()
    assert body["inbound"] == {
        "created": 0,
        "updated": 0,
        "deleted": 0,
        "skipped": 0,
        "errors": [],
    }
    assert body["outbound"]["created"] == 0
    # Still exactly one event.
    assert len(db.scalars(select(Event).where(Event.user_id == user.id)).all()) == 1


def test_sync_persists_token_and_last_synced(auth_client, db) -> None:
    user = _current_user(db)
    conn = _connection(db, user.id)
    _use_provider(_FakeProvider([ChangeSet(events=[], next_sync_token="tok-xyz")]))

    auth_client.post(f"/sync/connections/{conn.id}/sync")
    db.refresh(conn)
    assert conn.sync_token == "tok-xyz"
    assert conn.last_synced_at is not None


def test_sync_foreign_connection_is_404(auth_client, db) -> None:
    other = User(email="other@example.com", hashed_password="x")
    db.add(other)
    db.flush()
    conn = _connection(db, other.id)
    _use_provider(_FakeProvider())

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    assert resp.status_code == 404


def test_sync_unknown_connection_is_404(auth_client) -> None:
    _use_provider(_FakeProvider())
    resp = auth_client.post(f"/sync/connections/{uuid.uuid4()}/sync")
    assert resp.status_code == 404


def test_sync_requires_auth(client, db) -> None:
    user = User(email="solo@example.com", hashed_password="x")
    db.add(user)
    db.flush()
    conn = _connection(db, user.id)
    resp = client.post(f"/sync/connections/{conn.id}/sync")
    assert resp.status_code == 401


def test_upstream_failure_is_502(auth_client, db) -> None:
    user = _current_user(db)
    conn = _connection(db, user.id)
    _use_provider(_FakeProvider(fail_list=True))

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    assert resp.status_code == 502
    # No token material or provider internals leaked.
    assert "token" not in resp.text.lower()


def test_success_records_ok_status(auth_client, db) -> None:
    user = _current_user(db)
    conn = _connection(db, user.id)
    _use_provider(_FakeProvider([ChangeSet(events=[], next_sync_token="t")]))

    auth_client.post(f"/sync/connections/{conn.id}/sync")
    db.refresh(conn)
    assert conn.last_sync_status == SYNC_STATUS_OK
    assert conn.last_sync_error is None


def test_transient_failure_records_error_status(auth_client, db) -> None:
    user = _current_user(db)
    conn = _connection(db, user.id)
    _use_provider(_FakeProvider(fail_list=True))

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    assert resp.status_code == 502
    db.refresh(conn)
    assert conn.last_sync_status == SYNC_STATUS_ERROR
    assert conn.last_sync_error
    assert conn.last_error_at is not None
    # The failure reason is user-safe, never token material.
    assert "token" not in (conn.last_sync_error or "").lower()


def test_revoked_token_flags_reconnect_required(auth_client, db) -> None:
    user = _current_user(db)
    conn = _connection(db, user.id)
    _use_provider(_FakeProvider(revoked=True))

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    assert resp.status_code == 409
    assert "reconnect" in resp.text.lower()
    db.refresh(conn)
    assert conn.last_sync_status == SYNC_STATUS_RECONNECT_REQUIRED


def test_undecryptable_token_flags_reconnect_required(auth_client, db, monkeypatch) -> None:
    """A rotated-away key (ciphertext no longer decryptable) forces a reconnect."""
    import app.services.crypto as crypto

    user = _current_user(db)
    conn = _connection(db, user.id)
    # Swap the key so the stored ciphertext can't be decrypted anymore.
    from cryptography.fernet import Fernet

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )
    _use_provider(_FakeProvider([ChangeSet(events=[], next_sync_token="t")]))

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    assert resp.status_code == 409
    db.refresh(conn)
    assert conn.last_sync_status == SYNC_STATUS_RECONNECT_REQUIRED


def test_inbound_then_local_push_summary(auth_client, db, monkeypatch) -> None:
    """With outbound on, a pre-existing local event is pushed while inbound pulls one."""
    _set_outbound(monkeypatch, True)
    user = _current_user(db)
    conn = _connection(db, user.id)
    db.add(Event(user_id=user.id, title="MyLocal", start_at=START, end_at=END))
    db.commit()
    _use_provider(_FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="t")]))

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")
    body = resp.json()
    assert body["inbound"]["created"] == 1  # pulled g-1
    assert body["outbound"]["created"] == 1  # pushed MyLocal


# --- SYNC_OUTBOUND_ENABLED (review remediation D6) -------------------------


def _pending_local_changes(db, user_id, conn) -> None:
    """Local state a push acts on: a new event, an edited import, a deleted import."""
    db.add(Event(user_id=user_id, title="LocalOnly", start_at=START, end_at=END))
    edited = Event(user_id=user_id, title="EditedHere", start_at=START, end_at=END)
    db.add(edited)
    db.flush()
    # An imported event saved in the event form after its last sync.
    db.add(
        SyncedEvent(
            connection_id=conn.id,
            event_id=edited.id,
            external_uid="g-edited",
            origin="external",
            external_updated_at=LONG_AGO,
            local_updated_at=LONG_AGO,
        )
    )
    # A tombstone: the local copy of an imported event was deleted.
    db.add(
        SyncedEvent(
            connection_id=conn.id, event_id=None, external_uid="g-deleted", origin="external"
        )
    )
    db.commit()


def test_outbound_sync_is_off_by_default() -> None:
    assert Settings.model_fields["sync_outbound_enabled"].default is False


def test_outbound_off_sync_never_writes_to_provider(auth_client, db, monkeypatch) -> None:
    """With outbound off, a sync still pulls but never calls upsert_event or delete_event."""
    _set_outbound(monkeypatch, False)
    user = _current_user(db)
    conn = _connection(db, user.id)
    _pending_local_changes(db, user.id, conn)
    provider = _FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="t")])
    _use_provider(provider)

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")

    assert resp.status_code == 200
    body = resp.json()
    assert body["inbound"]["created"] == 1
    assert body["outbound"] == ZERO_COUNTS
    assert provider.upserts == []
    assert provider.deletes == []
    db.refresh(conn)
    assert conn.last_sync_status == SYNC_STATUS_OK
    assert conn.sync_token == "t"


def test_outbound_on_sync_pushes_the_same_changes(auth_client, db, monkeypatch) -> None:
    """Control for the test above: with outbound on, the same local state is pushed."""
    _set_outbound(monkeypatch, True)
    user = _current_user(db)
    conn = _connection(db, user.id)
    _pending_local_changes(db, user.id, conn)
    provider = _FakeProvider([ChangeSet(events=[_ext("g-1")], next_sync_token="t")])
    _use_provider(provider)

    resp = auth_client.post(f"/sync/connections/{conn.id}/sync")

    assert resp.status_code == 200
    outbound = resp.json()["outbound"]
    assert (outbound["created"], outbound["updated"], outbound["deleted"]) == (1, 1, 1)
    assert sorted(provider.upserts, key=lambda u: u[1]) == [
        ("g-edited", "EditedHere"),
        (None, "LocalOnly"),
    ]
    assert provider.deletes == ["g-deleted"]
