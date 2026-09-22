"""Resource type lookup (time / energy / money)."""

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ResourceType(Base):
    __tablename__ = "resource_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(64))
    unit: Mapped[str] = mapped_column(String(32))
    # Time is computed from event duration rather than entered as a cost.
    is_derived_from_duration: Mapped[bool] = mapped_column(Boolean, default=False)
    # Energy may be negative (restorative events); money/time may not.
    allows_negative: Mapped[bool] = mapped_column(Boolean, default=False)
