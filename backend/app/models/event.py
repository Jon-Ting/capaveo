"""Event and per-resource estimated cost models."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.tag import event_tag


class Event(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    all_day: Mapped[bool] = mapped_column(default=False)
    tz: Mapped[str] = mapped_column(String(64), default="UTC")
    # RFC 5545 RRULE string; null for non-recurring events.
    rrule: Mapped[str | None] = mapped_column(Text, default=None)
    # Comma-separated ISO datetimes cancelled from the recurrence (EXDATE).
    exdates: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="events")  # noqa: F821
    costs: Mapped[list["EventCost"]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )
    # What single occurrences really cost; estimates stay series-wide in `costs`.
    actuals: Mapped[list["OccurrenceActual"]] = relationship(  # noqa: F821
        back_populates="event", cascade="all, delete-orphan"
    )
    tags: Mapped[list["Tag"]] = relationship(  # noqa: F821
        secondary=event_tag, back_populates="events"
    )

    __table_args__ = (CheckConstraint("end_at >= start_at", name="ck_event_end_after_start"),)


class EventCost(Base):
    """An event's estimate for one resource, shared by all its occurrences."""

    __tablename__ = "event_costs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    resource_type_id: Mapped[int] = mapped_column(ForeignKey("resource_types.id"))
    estimated_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))

    event: Mapped["Event"] = relationship(back_populates="costs")
    resource_type: Mapped["ResourceType"] = relationship()  # noqa: F821
