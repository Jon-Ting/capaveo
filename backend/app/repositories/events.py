"""User-scoped data access for events. Every query is filtered by user_id."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.event import Event

# Costs, logged actuals and tags are read for nearly every event, so load them up front.
_RELATED = (selectinload(Event.costs), selectinload(Event.actuals), selectinload(Event.tags))


def list_events(db: Session, user_id: uuid.UUID) -> Sequence[Event]:
    """Return all events owned by the given user."""
    stmt = select(Event).where(Event.user_id == user_id).options(*_RELATED).order_by(Event.start_at)
    return db.scalars(stmt).all()


def get_event(db: Session, user_id: uuid.UUID, event_id: uuid.UUID) -> Event | None:
    """Return one event owned by the user, or None (never another user's row)."""
    stmt = select(Event).where(Event.id == event_id, Event.user_id == user_id).options(*_RELATED)
    return db.scalars(stmt).first()
