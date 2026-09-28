"""FastAPI application entrypoint and router wiring."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import (
    aggregates,
    auth,
    budgets,
    calendar_sync,
    calibration,
    events,
    tags,
)

logger = logging.getLogger(__name__)

_DEV_JWT_SECRET = "dev-only-change-me"


def check_production_secrets() -> None:
    """Refuse to run outside dev with dev-default secrets. Never logs secret values."""
    if settings.is_dev:
        return
    if settings.jwt_secret == _DEV_JWT_SECRET:
        raise RuntimeError(
            f"JWT_SECRET is still the dev default in environment "
            f"'{settings.environment}'; set a real secret before deploying."
        )
    if not settings.sync_token_encryption_key:
        raise RuntimeError(
            f"SYNC_TOKEN_ENCRYPTION_KEY is unset in environment "
            f"'{settings.environment}'; set a Fernet key before deploying."
        )


check_production_secrets()

app = FastAPI(title="Capaveo")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(auth.router)
app.include_router(events.router)
app.include_router(tags.router)
app.include_router(aggregates.router)
app.include_router(budgets.router)
app.include_router(calibration.router)
app.include_router(calendar_sync.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}
