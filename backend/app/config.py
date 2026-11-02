"""Application settings loaded from environment."""

from pathlib import Path
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env lives at the repo root, one level above backend/.
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"
    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24
    cors_origins: str = "http://localhost:3000"
    # Base URL of the frontend SPA. The OAuth callback redirects here (to the
    # dashboard) so the user lands back in the app instead of on raw JSON.
    frontend_url: str = "http://localhost:3000"
    # Deployment environment; "dev" relaxes prod-only safety checks.
    environment: str = "dev"
    # Override the auth-cookie Secure flag; None means "secure unless dev".
    cookie_secure: bool | None = None

    # Calendar sync (V2) — Google OAuth. Empty in dev when not connecting a real
    # calendar. Referenced by key name only; never logged.
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/sync/google/callback"
    # Fernet key for encrypting stored OAuth refresh tokens at rest. Must be a real
    # value in non-dev (guarded at startup). Empty is the dev-only default.
    sync_token_encryption_key: str = ""
    # Outbound sync (Capaveo -> provider). Off by default: a sync only pulls, because
    # pushing can overwrite provider fields Capaveo doesn't edit yet.
    sync_outbound_enabled: bool = False

    # Rate limiting (in-process, per-instance). Auth guards login/register by client
    # IP; sync guards the manual trigger per user. Set a limit to 0 to disable.
    auth_rate_limit: int = 10  # max attempts...
    auth_rate_window_seconds: int = 60  # ...per this window, per IP
    sync_rate_limit: int = 20  # max sync triggers...
    sync_rate_window_seconds: int = 60  # ...per this window, per user

    @field_validator("cookie_secure", mode="before")
    @classmethod
    def _blank_cookie_secure_is_none(cls, v: Any) -> Any:
        """Treat an empty/whitespace env value as unset (None), not a parse error."""
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @property
    def is_dev(self) -> bool:
        """True when running in the local development environment."""
        return self.environment.lower() == "dev"

    @property
    def google_configured(self) -> bool:
        """True when a Google OAuth client is configured (id + secret both set)."""
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def auth_cookie_secure(self) -> bool:
        """Resolve the cookie Secure flag: explicit override, else secure unless dev."""
        if self.cookie_secure is not None:
            return self.cookie_secure
        return not self.is_dev


settings = Settings()
