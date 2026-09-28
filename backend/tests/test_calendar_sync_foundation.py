"""Foundation tests for calendar sync: token crypto, startup guard, and models."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.models.calendar_connection import CalendarConnection
from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.models.user import User


def _settings(**overrides) -> Settings:
    """Build a Settings instance with defaults overridden (env_file ignored)."""
    base = {
        "jwt_secret": "a-real-long-secret",
        "environment": "dev",
        "sync_token_encryption_key": "",
    }
    base.update(overrides)
    return Settings(**base)


def _make_user(db, email="sync@example.com") -> User:
    user = User(email=email, hashed_password="x")
    db.add(user)
    db.flush()
    return user


def _make_connection(db, user_id, **overrides) -> CalendarConnection:
    base = {
        "user_id": user_id,
        "provider": "google",
        "external_account": "u@gmail.com",
        "calendar_id": "primary",
        "encrypted_refresh_token": b"ciphertext",
    }
    base.update(overrides)
    conn = CalendarConnection(**base)
    db.add(conn)
    db.flush()
    return conn


# --- Token crypto ----------------------------------------------------------


def test_encrypt_decrypt_round_trip(monkeypatch) -> None:
    import app.services.crypto as crypto

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )
    plaintext = "1//super-secret-refresh-token"
    ciphertext = crypto.encrypt_token(plaintext)
    assert isinstance(ciphertext, bytes)
    assert ciphertext != plaintext.encode("utf-8")  # not stored in the clear
    assert crypto.decrypt_token(ciphertext) == plaintext


def test_encrypt_without_key_raises(monkeypatch) -> None:
    import app.services.crypto as crypto

    monkeypatch.setattr(crypto.settings, "sync_token_encryption_key", "")
    with pytest.raises(crypto.TokenCryptoError):
        crypto.encrypt_token("x")


def test_invalid_key_raises(monkeypatch) -> None:
    import app.services.crypto as crypto

    monkeypatch.setattr(crypto.settings, "sync_token_encryption_key", "not-a-valid-fernet-key")
    with pytest.raises(crypto.TokenCryptoError):
        crypto.encrypt_token("x")


def test_decrypt_tampered_ciphertext_raises(monkeypatch) -> None:
    import app.services.crypto as crypto

    monkeypatch.setattr(
        crypto.settings, "sync_token_encryption_key", Fernet.generate_key().decode()
    )
    good = crypto.encrypt_token("token")
    # Flip a byte in the middle of the token so the HMAC no longer verifies.
    tampered = bytearray(good)
    tampered[len(tampered) // 2] ^= 0x01
    with pytest.raises(crypto.TokenCryptoError):
        crypto.decrypt_token(bytes(tampered))


def test_key_rotation_decrypts_old_and_reencrypts_new(monkeypatch) -> None:
    """A token encrypted under the old key still decrypts once the new key leads."""
    import app.services.crypto as crypto

    old_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()

    # Encrypt under the old key only.
    monkeypatch.setattr(crypto.settings, "sync_token_encryption_key", old_key)
    ciphertext = crypto.encrypt_token("1//refresh")

    # Rotate: new key leads, old key retained for decryption.
    monkeypatch.setattr(crypto.settings, "sync_token_encryption_key", f"{new_key},{old_key}")
    assert crypto.decrypt_token(ciphertext) == "1//refresh"

    # A fresh write is encrypted under the new (primary) key: decryptable with
    # only the new key, no longer with only the old one.
    reencrypted = crypto.encrypt_token("1//refresh")
    monkeypatch.setattr(crypto.settings, "sync_token_encryption_key", new_key)
    assert crypto.decrypt_token(reencrypted) == "1//refresh"
    monkeypatch.setattr(crypto.settings, "sync_token_encryption_key", old_key)
    with pytest.raises(crypto.TokenCryptoError):
        crypto.decrypt_token(reencrypted)


# --- Startup guard ---------------------------------------------------------


def test_guard_trips_on_unset_encryption_key_in_prod(monkeypatch) -> None:
    import app.main as main

    monkeypatch.setattr(
        main, "settings", _settings(environment="production", sync_token_encryption_key="")
    )
    with pytest.raises(RuntimeError, match="SYNC_TOKEN_ENCRYPTION_KEY"):
        main.check_production_secrets()


def test_guard_allows_key_set_in_prod(monkeypatch) -> None:
    import app.main as main

    monkeypatch.setattr(
        main,
        "settings",
        _settings(
            environment="production", sync_token_encryption_key=Fernet.generate_key().decode()
        ),
    )
    main.check_production_secrets()  # must not raise


def test_guard_ignores_encryption_key_in_dev(monkeypatch) -> None:
    import app.main as main

    monkeypatch.setattr(
        main, "settings", _settings(environment="dev", sync_token_encryption_key="")
    )
    main.check_production_secrets()  # must not raise


# --- Models ----------------------------------------------------------------


def test_connection_persists(db) -> None:
    user = _make_user(db)
    conn = _make_connection(db, user.id)
    stored = db.get(CalendarConnection, conn.id)
    assert stored is not None
    assert stored.provider == "google"
    assert stored.sync_token is None
    assert stored.last_synced_at is None


def test_connection_unique_per_account_calendar(db) -> None:
    user = _make_user(db)
    _make_connection(db, user.id)
    _make_connection(db, user.id, calendar_id="other")  # different calendar OK
    with pytest.raises(IntegrityError):
        _make_connection(db, user.id)  # same account+calendar clashes


def test_synced_event_unique_per_connection_external_uid(db) -> None:
    user = _make_user(db)
    conn = _make_connection(db, user.id)
    now = datetime.now(UTC)
    ev = Event(user_id=user.id, title="E", start_at=now, end_at=now + timedelta(hours=1))
    db.add(ev)
    db.flush()
    db.add(SyncedEvent(connection_id=conn.id, event_id=ev.id, external_uid="gcal-1"))
    db.flush()
    db.add(SyncedEvent(connection_id=conn.id, event_id=ev.id, external_uid="gcal-1"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_disconnect_cascades_to_synced_events(db) -> None:
    user = _make_user(db)
    conn = _make_connection(db, user.id)
    now = datetime.now(UTC)
    ev = Event(user_id=user.id, title="E", start_at=now, end_at=now + timedelta(hours=1))
    db.add(ev)
    db.flush()
    db.add(SyncedEvent(connection_id=conn.id, event_id=ev.id, external_uid="gcal-1"))
    db.flush()

    db.delete(conn)
    db.flush()
    assert db.scalars(select(SyncedEvent)).all() == []
    # The event itself survives disconnection.
    assert db.get(Event, ev.id) is not None


def test_event_delete_tombstones_synced_event(db) -> None:
    """Deleting a local event nulls the mapping's event_id (SET NULL) rather than
    removing it, so the next outbound sync can propagate the delete externally."""
    user = _make_user(db)
    conn = _make_connection(db, user.id)
    now = datetime.now(UTC)
    ev = Event(user_id=user.id, title="E", start_at=now, end_at=now + timedelta(hours=1))
    db.add(ev)
    db.flush()
    mapping = SyncedEvent(connection_id=conn.id, event_id=ev.id, external_uid="gcal-1")
    db.add(mapping)
    db.flush()

    db.delete(ev)
    db.flush()
    db.refresh(mapping, attribute_names=["event_id"])
    # Mapping survives as a tombstone; connection unaffected.
    assert db.scalars(select(SyncedEvent)).all() == [mapping]
    assert mapping.event_id is None
    assert db.get(CalendarConnection, conn.id) is not None


def test_connections_scoped_by_user(db) -> None:
    u1 = _make_user(db, "one@example.com")
    u2 = _make_user(db, "two@example.com")
    _make_connection(db, u1.id)
    u1_conns = db.scalars(
        select(CalendarConnection).where(CalendarConnection.user_id == u1.id)
    ).all()
    u2_conns = db.scalars(
        select(CalendarConnection).where(CalendarConnection.user_id == u2.id)
    ).all()
    assert len(u1_conns) == 1
    assert len(u2_conns) == 0
    assert (
        db.scalars(
            select(CalendarConnection).where(CalendarConnection.user_id == uuid.uuid4())
        ).all()
        == []
    )
