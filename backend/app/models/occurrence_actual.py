"""What one occurrence of an event really cost, per user-entered resource."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class OccurrenceActual(Base):
    __tablename__ = "occurrence_actuals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    # The occurrence's start as recurrence expansion yields it (a UTC instant). A one-off
    # event's only occurrence is its start_at.
    occurrence_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resource_type_id: Mapped[int] = mapped_column(ForeignKey("resource_types.id"))
    actual_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    event: Mapped["Event"] = relationship(back_populates="actuals")  # noqa: F821

    __table_args__ = (
        # One actual per occurrence and resource. Checked at commit, so moving several
        # actuals of a series in one transaction can't collide halfway through.
        UniqueConstraint(
            "event_id",
            "occurrence_start",
            "resource_type_id",
            name="uq_occurrence_actual",
            deferrable=True,
            initially="DEFERRED",
        ),
    )
