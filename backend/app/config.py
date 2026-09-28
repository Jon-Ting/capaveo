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
    # Deployment environment; "dev" relaxes prod-only safety checks.
    environment: str = "dev"
    # Override the auth-cookie Secure flag; None means "secure unless dev".
    cookie_secure: bool | None = None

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
    def auth_cookie_secure(self) -> bool:
        """Resolve the cookie Secure flag: explicit override, else secure unless dev."""
        if self.cookie_secure is not None:
            return self.cookie_secure
        return not self.is_dev


settings = Settings()
