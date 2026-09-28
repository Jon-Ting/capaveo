"""Calendar-sync request/response schemas. Never exposes tokens or secrets."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ConnectionOut(BaseModel):
    """A calendar connection as seen by the client. Deliberately token-free."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: str
    external_account: str
    calendar_id: str
    last_synced_at: datetime | None = None
    last_sync_status: str | None = None
    last_sync_error: str | None = None
    last_error_at: datetime | None = None


class ConnectStartOut(BaseModel):
    """The provider authorization URL the frontend redirects the user to."""

    authorization_url: str


class OAuthCallbackIn(BaseModel):
    """Query parameters returned by the provider on the OAuth redirect."""

    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=4096)


class SyncErrorItem(BaseModel):
    ref: str
    reason: str


class DirectionSummary(BaseModel):
    """Per-direction counts for one sync run."""

    created: int = 0
    updated: int = 0
    deleted: int = 0
    skipped: int = 0
    errors: list[SyncErrorItem] = Field(default_factory=list)


class SyncSummaryOut(BaseModel):
    """Outcome of a manual sync: inbound and outbound direction summaries."""

    inbound: DirectionSummary
    outbound: DirectionSummary
