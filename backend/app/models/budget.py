"""Budget model: per-resource, per-period load ceilings (optionally tag-scoped)."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Budget(Base):
    __tablename__ = "budgets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    resource_type_id: Mapped[int] = mapped_column(ForeignKey("resource_types.id"))
    granularity: Mapped[str] = mapped_column(String(8))  # day|week|month|year
    limit_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # Optional per-tag scope; deleting the tag removes the budget (CASCADE).
    tag_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), default=None, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    resource_type: Mapped["ResourceType"] = relationship()  # noqa: F821
    tag: Mapped["Tag"] = relationship()  # noqa: F821

    __table_args__ = (
        CheckConstraint("limit_amount >= 0", name="ck_budget_limit_non_negative"),
        # Postgres treats NULLs as distinct in a plain UNIQUE, so global budgets
        # (tag_id IS NULL) would not clash. Two partial unique indexes enforce
        # one budget per scope in both the tag-scoped and global cases.
        Index(
            "uq_budget_scope_tagged",
            "user_id",
            "resource_type_id",
            "granularity",
            "tag_id",
            unique=True,
            postgresql_where=tag_id.isnot(None),
        ),
        Index(
            "uq_budget_scope_global",
            "user_id",
            "resource_type_id",
            "granularity",
            unique=True,
            postgresql_where=tag_id.is_(None),
        ),
    )
