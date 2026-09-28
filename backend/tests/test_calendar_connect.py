"""Connect/disconnect OAuth endpoint tests. Provider is faked; no network."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.calendar_connection import CalendarConnection
from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.models.user import User
from app.routers.calendar_sync import get_google_provider
from app.services.crypto import decrypt_token
from app.services.oauth_state import issue_state
from app.services.providers.base import OAuthResult, ProviderError


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    """Give crypto a valid Fernet key for the whole module."""
    import app.services.crypto as crypto

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )


class _FakeProvider:
    """Stand-in Google provider: no HTTP, deterministic behavior."""

    def __init__(self, *, refresh_token="1//refresh", account="user@gmail.com", fail=False):
        self._refresh_token = refresh_token
        self._account = account
        self._fail = fail

    def build_authorization_url(self, *, state: str) -> str:
        return f"https://accounts.google.com/o/oauth2/v2/auth?state={state}"

    def exchange_code(self, *, code: str) -> OAuthResult:
        if self._fail:
            raise ProviderError("boom")
        return OAuthResult(refresh_token=self._refresh_token, external_account=self._account)


def _use_provider(client, provider) -> None:
    from app.main import app

    app.dependency_overrides[get_google_provider] = lambda: provider


def _current_user(db) -> User:
    return db.scalars(select(User).where(User.email == "owner@example.com")).one()


# --- connect ---------------------------------------------------------------


def test_connect_returns_google_url(auth_client) -> None:
    _use_provider(auth_client, _FakeProvider())
    resp = auth_client.post("/sync/google/connect")
    assert resp.status_code == 200
    url = resp.json()["authorization_url"]
    assert url.startswith("https://accounts.google.com/")
    assert "state=" in url


def test_connect_requires_auth(client) -> None:
    resp = client.post("/sync/google/connect")
    assert resp.status_code == 401


# --- callback --------------------------------------------------------------


def test_callback_persists_encrypted_token_and_hides_it(auth_client, db) -> None:
    _use_provider(auth_client, _FakeProvider(refresh_token="1//secret-token"))
    user = _current_user(db)
    state = issue_state(user.id, "google")

    resp = auth_client.get("/sync/google/callback", params={"code": "abc", "state": state})
    assert resp.status_code == 200
    body = resp.json()
    # Response must never carry token material.
    assert "encrypted_refresh_token" not in body
    assert "token" not in str(body).lower()
    assert body["external_account"] == "user@gmail.com"

    # Stored token is ciphertext, not the plaintext, and decrypts back.
    conn = db.scalars(select(CalendarConnection)).one()
    assert conn.encrypted_refresh_token != b"1//secret-token"
    assert decrypt_token(conn.encrypted_refresh_token) == "1//secret-token"


def test_callback_rejects_tampered_state(auth_client) -> None:
    _use_provider(auth_client, _FakeProvider())
    resp = auth_client.get(
        "/sync/google/callback", params={"code": "abc", "state": "not-a-valid-jwt"}
    )
    assert resp.status_code == 400


def test_callback_rejects_state_for_another_user(auth_client) -> None:
    _use_provider(auth_client, _FakeProvider())
    # A validly-signed state, but bound to a different user id.
    foreign_state = issue_state(uuid.uuid4(), "google")
    resp = auth_client.get("/sync/google/callback", params={"code": "abc", "state": foreign_state})
    assert resp.status_code == 400


def test_callback_rejects_state_with_wrong_provider(auth_client, db) -> None:
    _use_provider(auth_client, _FakeProvider())
    user = _current_user(db)
    wrong = issue_state(user.id, "microsoft")  # provider mismatch
    resp = auth_client.get("/sync/google/callback", params={"code": "abc", "state": wrong})
    assert resp.status_code == 400


def test_callback_provider_failure_is_502(auth_client, db) -> None:
    _use_provider(auth_client, _FakeProvider(fail=True))
    user = _current_user(db)
    state = issue_state(user.id, "google")
    resp = auth_client.get("/sync/google/callback", params={"code": "abc", "state": state})
    assert resp.status_code == 502


def test_reconnect_updates_existing_connection(auth_client, db) -> None:
    user = _current_user(db)
    # First connect.
    _use_provider(auth_client, _FakeProvider(refresh_token="1//first"))
    auth_client.get(
        "/sync/google/callback", params={"code": "a", "state": issue_state(user.id, "google")}
    )
    # Reconnect with a new token for the same account.
    _use_provider(auth_client, _FakeProvider(refresh_token="1//second"))
    auth_client.get(
        "/sync/google/callback", params={"code": "b", "state": issue_state(user.id, "google")}
    )
    conns = db.scalars(select(CalendarConnection)).all()
    assert len(conns) == 1  # updated, not duplicated
    assert decrypt_token(conns[0].encrypted_refresh_token) == "1//second"


# --- list / disconnect -----------------------------------------------------


def test_list_connections_scoped_to_user(auth_client, db) -> None:
    _use_provider(auth_client, _FakeProvider())
    user = _current_user(db)
    auth_client.get(
        "/sync/google/callback", params={"code": "a", "state": issue_state(user.id, "google")}
    )
    # A connection belonging to a different user must not appear.
    other = User(email="other@example.com", hashed_password="x")
    db.add(other)
    db.flush()
    db.add(
        CalendarConnection(
            user_id=other.id,
            provider="google",
            external_account="other@gmail.com",
            calendar_id="primary",
            encrypted_refresh_token=b"x",
        )
    )
    db.flush()

    resp = auth_client.get("/sync/connections")
    assert resp.status_code == 200
    accounts = {c["external_account"] for c in resp.json()}
    assert accounts == {"user@gmail.com"}


def test_disconnect_removes_connection_and_mappings(auth_client, db) -> None:
    _use_provider(auth_client, _FakeProvider())
    user = _current_user(db)
    auth_client.get(
        "/sync/google/callback", params={"code": "a", "state": issue_state(user.id, "google")}
    )
    conn = db.scalars(select(CalendarConnection)).one()
    now = datetime.now(UTC)
    ev = Event(user_id=user.id, title="E", start_at=now, end_at=now + timedelta(hours=1))
    db.add(ev)
    db.flush()
    db.add(SyncedEvent(connection_id=conn.id, event_id=ev.id, external_uid="gcal-1"))
    db.commit()

    resp = auth_client.delete(f"/sync/connections/{conn.id}")
    assert resp.status_code == 204
    assert db.scalars(select(CalendarConnection)).all() == []
    assert db.scalars(select(SyncedEvent)).all() == []
    # The event itself is not deleted by disconnecting.
    assert db.get(Event, ev.id) is not None


def test_disconnect_foreign_connection_is_404(auth_client, db) -> None:
    other = User(email="other@example.com", hashed_password="x")
    db.add(other)
    db.flush()
    conn = CalendarConnection(
        user_id=other.id,
        provider="google",
        external_account="other@gmail.com",
        calendar_id="primary",
        encrypted_refresh_token=b"x",
    )
    db.add(conn)
    db.commit()

    resp = auth_client.delete(f"/sync/connections/{conn.id}")
    assert resp.status_code == 404
    # Still there — not another user's to delete.
    assert db.get(CalendarConnection, conn.id) is not None
