"""Production-hardening tests: cookie Secure flag and JWT-secret startup guard."""

import pytest

from app.config import Settings
from app.main import check_production_secrets


def _settings(**overrides) -> Settings:
    """Build a Settings instance with defaults overridden (env_file ignored)."""
    base = {
        "jwt_secret": "dev-only-change-me",
        "environment": "dev",
        "cookie_secure": None,
    }
    base.update(overrides)
    return Settings(**base)


def test_cookie_insecure_in_dev() -> None:
    assert _settings(environment="dev").auth_cookie_secure is False


def test_cookie_secure_outside_dev() -> None:
    assert _settings(environment="production").auth_cookie_secure is True


def test_cookie_secure_explicit_override_wins() -> None:
    # Explicit override beats the environment-derived default, both directions.
    assert _settings(environment="dev", cookie_secure=True).auth_cookie_secure is True
    assert _settings(environment="production", cookie_secure=False).auth_cookie_secure is False


def test_blank_cookie_secure_treated_as_unset() -> None:
    # An empty env value (e.g. compose passing COOKIE_SECURE with no value) must not
    # crash; it falls back to the environment-derived default.
    assert _settings(environment="dev", cookie_secure="").auth_cookie_secure is False
    assert _settings(environment="production", cookie_secure="   ").auth_cookie_secure is True


def test_startup_guard_trips_on_default_secret_in_prod(monkeypatch) -> None:
    import app.main as main

    monkeypatch.setattr(main, "settings", _settings(environment="production"))
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        check_production_secrets()


def test_startup_guard_allows_default_secret_in_dev(monkeypatch) -> None:
    import app.main as main

    monkeypatch.setattr(main, "settings", _settings(environment="dev"))
    check_production_secrets()  # must not raise


def test_startup_guard_allows_real_secret_in_prod(monkeypatch) -> None:
    from cryptography.fernet import Fernet

    import app.main as main

    monkeypatch.setattr(
        main,
        "settings",
        _settings(
            environment="production",
            jwt_secret="a-real-long-secret",
            # Sync's encryption key is also required in non-dev (see check_production_secrets).
            sync_token_encryption_key=Fernet.generate_key().decode(),
        ),
    )
    check_production_secrets()  # must not raise


def test_login_cookie_secure_follows_settings(client, monkeypatch) -> None:
    """The login endpoint's Set-Cookie honors the resolved secure flag."""
    from app.routers import auth as auth_router

    monkeypatch.setattr(auth_router.settings, "environment", "production")
    monkeypatch.setattr(auth_router.settings, "cookie_secure", None)
    client.post("/auth/register", json={"email": "sec@example.com", "password": "supersecret1"})
    resp = client.post("/auth/login", json={"email": "sec@example.com", "password": "supersecret1"})
    assert resp.status_code == 200
    set_cookie = resp.headers.get("set-cookie", "")
    assert "Secure" in set_cookie
