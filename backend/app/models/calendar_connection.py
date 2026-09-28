"""External calendar connection: provider account + encrypted OAuth credentials."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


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
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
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
