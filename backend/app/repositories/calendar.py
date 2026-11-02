"""User-scoped data access for calendar connections and synced-event mappings.

Every connection query is filtered by user_id. SyncedEvent rows reach the user
through their owning connection, never by external_uid alone.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.calendar_connection import CalendarConnection
from app.models.synced_event import SyncedEvent


def list_connections(db: Session, user_id: uuid.UUID) -> Sequence[CalendarConnection]:
    """Return all calendar connections owned by the given user."""
    stmt = (
        select(CalendarConnection)
        .where(CalendarConnection.user_id == user_id)
        .order_by(CalendarConnection.created_at)
    )
    return db.scalars(stmt).all()


def get_connection(
    db: Session, user_id: uuid.UUID, connection_id: uuid.UUID
) -> CalendarConnection | None:
    """Return one connection owned by the user, or None (never another user's)."""
    stmt = select(CalendarConnection).where(
        CalendarConnection.id == connection_id,
        CalendarConnection.user_id == user_id,
    )
    return db.scalars(stmt).first()


def find_connection_by_account(
    db: Session,
    user_id: uuid.UUID,
    provider: str,
    external_account: str,
    calendar_id: str,
) -> CalendarConnection | None:
    """Look up an existing connection for the same account+calendar (for reconnect)."""
    stmt = select(CalendarConnection).where(
        CalendarConnection.user_id == user_id,
        CalendarConnection.provider == provider,
        CalendarConnection.external_account == external_account,
        CalendarConnection.calendar_id == calendar_id,
    )
    return db.scalars(stmt).first()


def get_synced_event(
    db: Session, connection_id: uuid.UUID, external_uid: str
) -> SyncedEvent | None:
    """Return the mapping for an external event within a connection, or None."""
    stmt = select(SyncedEvent).where(
        SyncedEvent.connection_id == connection_id,
        SyncedEvent.external_uid == external_uid,
    )
    return db.scalars(stmt).first()


def get_synced_event_for_local(
    db: Session, connection_id: uuid.UUID, event_id: uuid.UUID
) -> SyncedEvent | None:
    """Return the mapping for a local event within a connection, or None."""
    stmt = select(SyncedEvent).where(
        SyncedEvent.connection_id == connection_id,
        SyncedEvent.event_id == event_id,
    )
    return db.scalars(stmt).first()


def list_synced_events(db: Session, connection_id: uuid.UUID) -> Sequence[SyncedEvent]:
    """Return all mappings for a connection."""
    stmt = select(SyncedEvent).where(SyncedEvent.connection_id == connection_id)
    return db.scalars(stmt).all()


def event_has_external_origin_elsewhere(
    db: Session, connection_id: uuid.UUID, event_id: uuid.UUID
) -> bool:
    """True when the event was imported (origin='external') through another connection.

    Such an event belongs to that other connection and must never be pushed out through
    this one, or a second connected account would receive the first account's events.
    """
    stmt = select(SyncedEvent.id).where(
        SyncedEvent.event_id == event_id,
        SyncedEvent.connection_id != connection_id,
        SyncedEvent.origin == "external",
    )
    return db.scalars(stmt).first() is not None
