"""Business logic for creating, updating, and serializing events."""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.event import Event, EventCost
from app.models.tag import Tag
from app.repositories.resource_types import resource_key_map, resource_type_by_key
from app.schemas.event import (
    CostOut,
    EstimateOut,
    EventCreate,
    EventOut,
    EventUpdate,
    OccurrenceOut,
    TagRef,
)
from app.services.occurrence_actuals import (
    actuals_by_occurrence,
    move_actuals_by_map,
    move_single_event_actuals,
    reanchor_actuals,
)
from app.services.recurrence import (
    RecurrenceError,
    as_utc,
    expand_occurrences,
    parse_exdates,
    reanchor_exdates,
    serialize_exdates,
    shift_instants,
    validate_rrule,
)
from app.services.tag_defaults import apply_tag_defaults


class ValidationError(Exception):
    """Raised for user-correctable input problems (mapped to HTTP 400)."""


class ConfirmRequiredError(Exception):
    """Raised when an edit would drop a series' cancelled dates/actuals (mapped to HTTP 409).

    The caller can retry with ``drop_series_edits=True`` to proceed.
    """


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
    """Replace the event's estimate rows from validated input (actuals are untouched)."""
    event.costs.clear()
    for cost in costs:
        rt = resource_type_by_key(db, cost.resource_key)
        if rt is None:
            raise ValidationError(f"Unknown resource key: {cost.resource_key}")
        event.costs.append(
            EventCost(resource_type_id=rt.id, estimated_amount=cost.estimated_amount)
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
    apply_tag_defaults(db, event)
    db.commit()
    db.refresh(event)
    return event


def _move_series_edits(
    event: Event,
    *,
    new_start,
    new_rrule: str | None,
    new_tz: str,
    drop_series_edits: bool,
) -> None:
    """Move or drop a series' cancelled dates and actuals when its start/rule/tz changes.

    - Start moved, rule unchanged: shift both onto the new occurrences (lossless).
    - Rule changed: there's no reliable mapping, so ask (ConfirmRequiredError) before dropping
      them, unless the caller confirmed with ``drop_series_edits``.
    - Only the tz changed on an unchanged series: re-anchor both to the re-zoned occurrences.
    - A one-off event (no rule, before and after): its single actual follows its start.
    """
    rule_changed = new_rrule != event.rrule
    start_changed = new_start != event.start_at

    if not rule_changed and not start_changed:
        if new_rrule is not None and new_tz != event.tz:
            # Same series in another zone: its occurrences move, so its cancelled dates and
            # logged actuals move too.
            event.exdates = reanchor_exdates(
                dtstart=event.start_at, rrule=new_rrule, exdates=event.exdates, tz=new_tz
            )
            reanchor_actuals(event, new_tz)
        return

    if event.rrule is None and new_rrule is None:
        # A one-off event's only occurrence is its start, so its actuals go with it.
        move_single_event_actuals(event, new_start)
        return

    # From here the event is (or was) a series. If nothing is cancelled or logged, there's
    # nothing to preserve.
    has_edits = bool(parse_exdates(event.exdates)) or bool(event.actuals)

    if not rule_changed:
        # Start moved, same rule: every occurrence shifts by the same step, so cancelled dates
        # and actuals follow their occurrences.
        instants = parse_exdates(event.exdates) | {
            as_utc(a.occurrence_start) for a in event.actuals
        }
        moved = (
            shift_instants(
                old_start=event.start_at,
                new_start=new_start,
                new_rrule=new_rrule,
                instants=instants,
                tz=new_tz,
            )
            if instants
            else {}
        )
        if moved is None:
            # A shifted date fell off the new series (an irregular rule); ask before dropping.
            if not drop_series_edits:
                raise ConfirmRequiredError(
                    "Moving the start would drop this series' cancelled dates"
                )
            event.exdates = None
            return
        event.exdates = serialize_exdates({moved[d] for d in parse_exdates(event.exdates)})
        move_actuals_by_map(event, moved)
        return

    # The rule changed: occurrences land on new dates with no reliable mapping.
    if has_edits and not drop_series_edits:
        raise ConfirmRequiredError(
            "Changing the repeat rule would drop this series' cancelled dates"
        )
    # Confirmed, or nothing to preserve: drop the cancelled dates. Actuals stay stored at their
    # old instants (they stop counting) rather than being guessed onto new occurrences.
    event.exdates = None


def update_event(
    db: Session, event: Event, payload: EventUpdate, *, drop_series_edits: bool = False
) -> Event:
    """Apply only the fields the client sent; omitted fields keep their stored value.

    Which fields were sent is read from ``model_fields_set``, so an omitted field is left
    unchanged while an explicit ``null`` (e.g. ``description``/``rrule``) still clears it.
    """
    sent = payload.model_fields_set
    # Effective values: the sent value where present, otherwise the stored one. These drive
    # cross-field validation and the EXDATE/actuals bookkeeping below.
    new_start = payload.start_at if "start_at" in sent else event.start_at
    new_end = payload.end_at if "end_at" in sent else event.end_at
    new_tz = payload.tz if ("tz" in sent and payload.tz is not None) else event.tz
    new_rrule = payload.rrule if "rrule" in sent else event.rrule
    if new_end < new_start:
        raise ValidationError("end_at must be on or after start_at")
    new_rrule = _validated_rrule(new_rrule, new_start)

    _move_series_edits(
        event,
        new_start=new_start,
        new_rrule=new_rrule,
        new_tz=new_tz,
        drop_series_edits=drop_series_edits,
    )

    if "title" in sent and payload.title is not None:
        event.title = payload.title
    if "description" in sent:
        event.description = payload.description
    event.start_at = new_start
    event.end_at = new_end
    if "all_day" in sent and payload.all_day is not None:
        event.all_day = payload.all_day
    event.tz = new_tz
    event.rrule = new_rrule
    if "costs" in sent and payload.costs is not None:
        _apply_costs(db, event, payload.costs)
    if "tag_ids" in sent and payload.tag_ids is not None:
        event.tags = _resolve_tags(db, event.user_id, payload.tag_ids)
    db.commit()
    db.refresh(event)
    return event


def delete_event(db: Session, event: Event) -> None:
    """Delete an event (cascades to costs, actuals and tag links)."""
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


def _occurrence_costs(
    event: Event, key_map: dict[int, str], actuals: dict[str, Decimal]
) -> list[CostOut]:
    """The event's estimates with one occurrence's actuals attached."""
    unmatched = dict(actuals)
    costs: list[CostOut] = []
    for cost in event.costs:
        key = key_map[cost.resource_type_id]
        costs.append(
            CostOut(
                resource_key=key,
                estimated_amount=cost.estimated_amount,
                actual_amount=unmatched.pop(key, None),
            )
        )
    # An actual logged without an estimate is measured against an estimate of 0.
    costs.extend(
        CostOut(resource_key=key, estimated_amount=Decimal("0"), actual_amount=amount)
        for key, amount in sorted(unmatched.items())
    )
    return costs


def expand_event_occurrences(db: Session, events, window_start, window_end) -> list[OccurrenceOut]:
    """Flatten events (recurring and single) into occurrences within a window.

    Each occurrence carries the event's estimates and only the actuals logged for it.
    """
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
        logged = actuals_by_occurrence(event, key_map)
        for occ_start in starts:
            results.append(
                OccurrenceOut(
                    event_id=event.id,
                    title=event.title,
                    start_at=occ_start,
                    end_at=occ_start + duration,
                    all_day=event.all_day,
                    duration_hours=round(duration.total_seconds() / 3600.0, 4),
                    is_recurring=event.rrule is not None,
                    costs=_occurrence_costs(event, key_map, logged.get(occ_start, {})),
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
            EstimateOut(
                resource_key=key_map[c.resource_type_id], estimated_amount=c.estimated_amount
            )
            for c in event.costs
        ],
        tags=[TagRef.model_validate(t) for t in event.tags],
    )
