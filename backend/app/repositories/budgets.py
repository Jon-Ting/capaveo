"""User-scoped data access for budgets. Every query is filtered by user_id."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.budget import Budget


def list_budgets(db: Session, user_id: uuid.UUID) -> Sequence[Budget]:
    """Return all budgets owned by the given user."""
    stmt = select(Budget).where(Budget.user_id == user_id).order_by(Budget.created_at)
    return db.scalars(stmt).all()


def get_budget(db: Session, user_id: uuid.UUID, budget_id: uuid.UUID) -> Budget | None:
    """Return one budget owned by the user, or None (never another user's row)."""
    stmt = select(Budget).where(Budget.id == budget_id, Budget.user_id == user_id)
    return db.scalars(stmt).first()
