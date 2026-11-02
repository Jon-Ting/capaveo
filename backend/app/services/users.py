"""Account settings for the current user."""

import logging
import uuid
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.security import hash_password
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


def set_sustainable_weekly_energy(db: Session, user: User, level: Decimal | None) -> None:
    """Store (or clear, with None) the user's sustainable weekly energy target."""
    user.sustainable_weekly_energy = level
    db.commit()
    db.refresh(user)


def set_user_currency(db: Session, user: User, currency: str) -> None:
    """Store the user's display currency (ISO 4217 code)."""
    user.currency = currency
    db.commit()
    db.refresh(user)


def change_password(db: Session, user: User, new_password: str) -> None:
    """Replace the user's password hash. The caller verifies the current password first."""
    user.hashed_password = hash_password(new_password)
    db.commit()
    logger.info("Changed password for user %s", user.id)


def delete_account(db: Session, user: User) -> None:
    """Delete the user and, by FK cascade, all their data (events, tags, budgets, sync)."""
    user_id = user.id
    # A direct DELETE lets Postgres cascade through every user-scoped table
    # (events -> costs/actuals/event_tags, tags, budgets, connections -> synced_events).
    # The ORM only tracks the events/tags relationships, so it would otherwise orphan
    # budgets and connections.
    db.execute(delete(User).where(User.id == user_id))
    db.commit()
    logger.info("Deleted account and all data for user %s", user_id)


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
