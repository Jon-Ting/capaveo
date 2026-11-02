"""Tag routes (minimal: create + list). Full CRUD/filtering arrives in a later task."""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.db import get_db
from app.models.tag import Tag
from app.models.user import User
from app.schemas.tag import TagCreate, TagOut, TagUpdate
from app.services.tag_palette import next_color

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tags", tags=["tags"])


def _get_owned_tag(db: Session, user: User, tag_id: uuid.UUID) -> Tag:
    """Fetch a tag owned by the user or raise 404 (never reveal others' rows)."""
    tag = db.scalars(select(Tag).where(Tag.id == tag_id, Tag.user_id == user.id)).first()
    if tag is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tag not found")
    return tag


@router.get("", response_model=list[TagOut])
def list_tags(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Tag]:
    """List the current user's tags."""
    return list(db.scalars(select(Tag).where(Tag.user_id == user.id).order_by(Tag.name)).all())


@router.post("", response_model=TagOut, status_code=status.HTTP_201_CREATED)
def create_tag(
    payload: TagCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Tag:
    """Create a tag for the current user."""
    # No colour given: pick a distinct palette colour, cycled by the user's tag count.
    color = payload.color
    if color is None:
        existing = db.scalar(select(func.count()).select_from(Tag).where(Tag.user_id == user.id))
        color = next_color(existing or 0)
    tag = Tag(
        user_id=user.id,
        name=payload.name,
        color=color,
        kind=payload.kind,
        default_energy=payload.default_energy,
        default_money=payload.default_money,
    )
    db.add(tag)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Tag name already exists"
        ) from exc
    db.refresh(tag)
    return tag


@router.put("/{tag_id}", response_model=TagOut)
def update_tag(
    tag_id: uuid.UUID,
    payload: TagUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Tag:
    """Update a tag's name, color, or kind."""
    tag = _get_owned_tag(db, user, tag_id)
    tag.name = payload.name
    tag.color = payload.color
    tag.kind = payload.kind
    tag.default_energy = payload.default_energy
    tag.default_money = payload.default_money
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Tag name already exists"
        ) from exc
    db.refresh(tag)
    return tag


@router.delete("/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tag(
    tag_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Delete a tag (unlinks it from events via the association cascade)."""
    tag = _get_owned_tag(db, user, tag_id)
    db.delete(tag)
    db.commit()
