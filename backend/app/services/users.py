"""Account settings for the current user."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.models.user import User
from app.services.occurrence_actuals import reanchor_actuals
from app.services.recurrence import reanchor_exdates
from app.services.timezones import DEFAULT_ZONE

logger = logging.getLogger(__name__)


def set_user_timezone(db: Session, user: User, zone: str) -> int:
    """Store the user's zone; return how many pre-zone events it re-anchored (usually 0)."""
    user.timezone = zone
    moved = 0
    # Only once, and only for a real zone: choosing UTC leaves those events correct as they are.
    if user.tz_backfill_pending and zone != DEFAULT_ZONE:
        moved = _reanchor_legacy_events(db, user.id, zone)
        user.tz_backfill_pending = False
    db.commit()
    db.refresh(user)
    if moved:
        logger.info("Re-anchored %d events of user %s to the user's new zone", moved, user.id)
    return moved


def _reanchor_legacy_events(db: Session, user_id: uuid.UUID, zone: str) -> int:
    """Move the user's events still on the old UTC default to `zone`; return the count."""
    # Synced events keep the provider's zone. All-day events are handled in task 1.6.
    synced = select(SyncedEvent.id).where(SyncedEvent.event_id == Event.id).exists()
    events = db.scalars(
        select(Event).where(
            Event.user_id == user_id,
            Event.tz == DEFAULT_ZONE,
            Event.all_day.is_(False),
            ~synced,
        )
    ).all()
    for event in events:
        if event.rrule is not None:
            # The series now repeats at local time, so cancelled dates and logged actuals
            # move with it.
            event.exdates = reanchor_exdates(
                dtstart=event.start_at, rrule=event.rrule, exdates=event.exdates, tz=zone
            )
            reanchor_actuals(event, zone)
        event.tz = zone
    return len(events)
