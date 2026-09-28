"""Mapping between a Capaveo event and its external calendar counterpart."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class SyncedEvent(Base):
    __tablename__ = "synced_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("calendar_connections.id", ondelete="CASCADE"), index=True
    )
    # SET NULL (not CASCADE): a deleted local event tombstones the mapping so the
    # next outbound sync can propagate the delete to the provider, then clean up.
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("events.id", ondelete="SET NULL"), index=True, default=None
    )
    external_uid: Mapped[str] = mapped_column(String(1024))  # provider event id
    # Last-sync watermarks driving last-writer-wins conflict resolution (UTC).
    external_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    local_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    origin: Mapped[str] = mapped_column(String(16), default="external")  # local|external
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    connection: Mapped["CalendarConnection"] = relationship(  # noqa: F821
        back_populates="synced_events"
    )
    event: Mapped["Event"] = relationship()  # noqa: F821

    __table_args__ = (
        UniqueConstraint("connection_id", "external_uid", name="uq_synced_connection_external"),
    )
