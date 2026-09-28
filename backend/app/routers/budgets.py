"""Budget routes: per-resource, per-period load ceilings with optional tag scope."""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.db import get_db
from app.models.budget import Budget
from app.models.tag import Tag
from app.models.user import User
from app.repositories.budgets import get_budget, list_budgets
from app.repositories.resource_types import resource_key_map, resource_type_by_key
from app.schemas.budget import BudgetCreate, BudgetOut, BudgetUpdate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/budgets", tags=["budgets"])

_DUPLICATE_DETAIL = "A budget with this resource, period, and tag scope already exists"


def _serialize(budget: Budget, key_map: dict[int, str]) -> BudgetOut:
    return BudgetOut(
        id=budget.id,
        resource_key=key_map[budget.resource_type_id],
        granularity=budget.granularity,
        limit_amount=budget.limit_amount,
        tag_id=budget.tag_id,
    )


def _resolve_resource_type_id(db: Session, resource_key: str) -> int:
    rt = resource_type_by_key(db, resource_key)
    if rt is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown resource key: {resource_key}"
        )
    return rt.id


def _validate_tag(db: Session, user: User, tag_id: uuid.UUID | None) -> None:
    """Reject a tag scope that isn't the user's own."""
    if tag_id is None:
        return
    owned = db.scalars(select(Tag).where(Tag.id == tag_id, Tag.user_id == user.id)).first()
    if owned is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Tag does not exist or is not yours"
        )


def _get_owned_budget(db: Session, user: User, budget_id: uuid.UUID) -> Budget:
    budget = get_budget(db, user.id, budget_id)
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found")
    return budget


@router.get("", response_model=list[BudgetOut])
def list_all(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[BudgetOut]:
    """List the current user's budgets."""
    key_map = resource_key_map(db)
    return [_serialize(b, key_map) for b in list_budgets(db, user.id)]


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
def create(
    payload: BudgetCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> BudgetOut:
    """Create a budget for the current user."""
    _validate_tag(db, user, payload.tag_id)
    budget = Budget(
        user_id=user.id,
        resource_type_id=_resolve_resource_type_id(db, payload.resource_key),
        granularity=payload.granularity,
        limit_amount=payload.limit_amount,
        tag_id=payload.tag_id,
    )
    db.add(budget)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_DUPLICATE_DETAIL) from exc
    db.refresh(budget)
    return _serialize(budget, resource_key_map(db))


@router.put("/{budget_id}", response_model=BudgetOut)
def replace(
    budget_id: uuid.UUID,
    payload: BudgetUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> BudgetOut:
    """Replace a budget's resource, granularity, limit, and tag scope."""
    budget = _get_owned_budget(db, user, budget_id)
    _validate_tag(db, user, payload.tag_id)
    budget.resource_type_id = _resolve_resource_type_id(db, payload.resource_key)
    budget.granularity = payload.granularity
    budget.limit_amount = payload.limit_amount
    budget.tag_id = payload.tag_id
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_DUPLICATE_DETAIL) from exc
    db.refresh(budget)
    return _serialize(budget, resource_key_map(db))


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    budget_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Delete a budget."""
    db.delete(_get_owned_budget(db, user, budget_id))
    db.commit()
