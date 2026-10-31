"""Business logic for creating, updating, and serializing events."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.event import Event, EventCost
from app.models.tag import Tag
from app.repositories.resource_types import resource_key_map, resource_type_by_key
from app.schemas.event import (
    CostOut,
    EventCreate,
    EventOut,
    EventUpdate,
    OccurrenceOut,
    TagRef,
)
from app.services.recurrence import (
    RecurrenceError,
    as_utc,
    expand_occurrences,
    parse_exdates,
    reanchor_exdates,
    serialize_exdates,
    validate_rrule,
)


class ValidationError(Exception):
    """Raised for user-correctable input problems (mapped to HTTP 400)."""


def _validated_rrule(rrule: str | None, dtstart) -> str | None:
    """Validate an optional RRULE against the event start; raise on bad input."""
    if rrule is None:
        return None
    try:
        validate_rrule(rrule, dtstart)
    except RecurrenceError as exc:
        raise ValidationError(str(exc)) from exc
    return rrule


def _duration_hours(event: Event) -> float:
    """Time cost derived from event duration."""
    return (event.end_at - event.start_at).total_seconds() / 3600.0


def _resolve_tags(db: Session, user_id: uuid.UUID, tag_ids: list[uuid.UUID]) -> list[Tag]:
    """Fetch the user's tags by id; reject ids that aren't theirs."""
    if not tag_ids:
        return []
    unique_ids = set(tag_ids)
    tags = db.scalars(select(Tag).where(Tag.user_id == user_id, Tag.id.in_(unique_ids))).all()
    if len(tags) != len(unique_ids):
        raise ValidationError("One or more tags do not exist or belong to another user")
    return list(tags)


def _apply_costs(db: Session, event: Event, costs) -> None:
    """Replace the event's cost rows from validated input."""
    event.costs.clear()
    for cost in costs:
        rt = resource_type_by_key(db, cost.resource_key)
        if rt is None:
            raise ValidationError(f"Unknown resource key: {cost.resource_key}")
        event.costs.append(
            EventCost(
                resource_type_id=rt.id,
                estimated_amount=cost.estimated_amount,
                actual_amount=cost.actual_amount,
            )
        )


def create_event(
    db: Session, user_id: uuid.UUID, payload: EventCreate, *, default_tz: str
) -> Event:
    """Create an event with its costs and tags; without a tz it takes `default_tz`."""
    event = Event(
        user_id=user_id,
        title=payload.title,
        description=payload.description,
        start_at=payload.start_at,
        end_at=payload.end_at,
        all_day=payload.all_day,
        tz=payload.tz or default_tz,
        rrule=_validated_rrule(payload.rrule, payload.start_at),
    )
    _apply_costs(db, event, payload.costs)
    event.tags = _resolve_tags(db, user_id, payload.tag_ids)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def update_event(db: Session, event: Event, payload: EventUpdate) -> Event:
    """Replace mutable fields, costs, and tags on an existing event (an omitted tz is kept)."""
    new_rrule = _validated_rrule(payload.rrule, payload.start_at)
    new_tz = payload.tz or event.tz
    # Cancelled-occurrence dates only make sense against the original rule/start.
    if new_rrule != event.rrule or payload.start_at != event.start_at:
        event.exdates = None
    elif new_rrule is not None and new_tz != event.tz:
        # Same series in another zone: its occurrences move, so its cancelled dates move too.
        event.exdates = reanchor_exdates(
            dtstart=event.start_at, rrule=new_rrule, exdates=event.exdates, tz=new_tz
        )
    event.title = payload.title
    event.description = payload.description
    event.start_at = payload.start_at
    event.end_at = payload.end_at
    event.all_day = payload.all_day
    event.tz = new_tz
    event.rrule = new_rrule
    _apply_costs(db, event, payload.costs)
    event.tags = _resolve_tags(db, event.user_id, payload.tag_ids)
    db.commit()
    db.refresh(event)
    return event


def delete_event(db: Session, event: Event) -> None:
    """Delete an event (cascades to costs and tag links)."""
    db.delete(event)
    db.commit()


def cancel_occurrence(db: Session, event: Event, occurrence_start) -> Event:
    """Add an EXDATE so a single occurrence of a recurring event is skipped."""
    if event.rrule is None:
        raise ValidationError("Event is not recurring")
    cancelled = parse_exdates(event.exdates)
    # Stored as a UTC instant; it must match the expanded occurrence exactly.
    cancelled.add(as_utc(occurrence_start))
    event.exdates = serialize_exdates(cancelled)
    db.commit()
    db.refresh(event)
    return event


def expand_event_occurrences(db: Session, events, window_start, window_end) -> list[OccurrenceOut]:
    """Flatten events (recurring and single) into occurrences within a window."""
    key_map = resource_key_map(db)
    results: list[OccurrenceOut] = []
    for event in events:
        starts = expand_occurrences(
            dtstart=event.start_at,
            rrule=event.rrule,
            exdates=event.exdates,
            window_start=window_start,
            window_end=window_end,
            tz=event.tz,
        )
        duration = event.end_at - event.start_at
        for occ_start in starts:
            results.append(
                OccurrenceOut(
                    event_id=event.id,
                    title=event.title,
                    start_at=occ_start,
                    end_at=occ_start + duration,
                    duration_hours=round(duration.total_seconds() / 3600.0, 4),
                    is_recurring=event.rrule is not None,
                    costs=[
                        CostOut(
                            resource_key=key_map[c.resource_type_id],
                            estimated_amount=c.estimated_amount,
                            actual_amount=c.actual_amount,
                        )
                        for c in event.costs
                    ],
                    tags=[TagRef.model_validate(t) for t in event.tags],
                )
            )
    results.sort(key=lambda o: o.start_at)
    return results


def serialize_event(db: Session, event: Event) -> EventOut:
    """Build the API representation, including derived duration and cost keys."""
    key_map = resource_key_map(db)
    return EventOut(
        id=event.id,
        title=event.title,
        description=event.description,
        start_at=event.start_at,
        end_at=event.end_at,
        all_day=event.all_day,
        tz=event.tz,
        rrule=event.rrule,
        duration_hours=round(_duration_hours(event), 4),
        costs=[
            CostOut(
                resource_key=key_map[c.resource_type_id],
                estimated_amount=c.estimated_amount,
                actual_amount=c.actual_amount,
            )
            for c in event.costs
        ],
        tags=[TagRef.model_validate(t) for t in event.tags],
    )
