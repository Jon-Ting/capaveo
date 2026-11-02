"""External calendar connection: provider account + encrypted OAuth credentials."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

# last_sync_status values.
SYNC_STATUS_OK = "ok"
SYNC_STATUS_ERROR = "error"
SYNC_STATUS_RECONNECT_REQUIRED = "reconnect_required"


class CalendarConnection(Base):
    __tablename__ = "calendar_connections"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))  # google (future: microsoft, apple)
    external_account: Mapped[str] = mapped_column(String(320))  # google account email/subject
    calendar_id: Mapped[str] = mapped_column(String(255))
    # Fernet-encrypted OAuth refresh token. NEVER stored plaintext, NEVER logged.
    encrypted_refresh_token: Mapped[bytes] = mapped_column(LargeBinary)
    # Provider incremental-sync cursor (Google nextSyncToken); null before first sync.
    sync_token: Mapped[str | None] = mapped_column(String(1024), default=None)
    # Whether to copy the user's pre-existing local events to the provider on first
    # connect. Off by default: a connect only imports unless the user opts in.
    push_existing: Mapped[bool] = mapped_column(Boolean, default=False)
    # Set when the user disconnects but keeps their imported events. The row and its
    # synced_events mappings survive (external ids preserved) so reconnecting the same
    # account re-links instead of duplicating; the refresh token is cleared on disconnect.
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Outcome of the most recent sync run: "ok", "error", or "reconnect_required"
    # (the stored credential is dead — user must reconnect). Null before first sync.
    last_sync_status: Mapped[str | None] = mapped_column(String(32), default=None)
    # Short, user-safe reason for the last failure. Never holds token/provider internals.
    last_sync_error: Mapped[str | None] = mapped_column(String(255), default=None)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    synced_events: Mapped[list["SyncedEvent"]] = relationship(  # noqa: F821
        back_populates="connection", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "provider",
            "external_account",
            "calendar_id",
            name="uq_connection_user_provider_account_calendar",
        ),
    )
