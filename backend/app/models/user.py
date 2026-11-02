"""User model."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, String, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    # IANA zone for the user's days, weeks, months, budgets and forecast.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")
    # ISO 4217 code money is displayed in; defaults to USD.
    currency: Mapped[str] = mapped_column(String(3), default="USD", server_default="USD")
    # True for accounts that existed before zones were stored: their first non-UTC zone
    # choice re-anchors their UTC events (services/users.py). New accounts start False.
    tz_backfill_pending: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Optional user-set sustainable weekly energy level. When set and no energy budget
    # applies, the forecast compares against this (scaled to the period) instead of the
    # recent average baseline. Null means "no target, use the baseline".
    sustainable_weekly_energy: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    events: Mapped[list["Event"]] = relationship(  # noqa: F821
        back_populates="user", cascade="all, delete-orphan"
    )
    tags: Mapped[list["Tag"]] = relationship(  # noqa: F821
        back_populates="user", cascade="all, delete-orphan"
    )
