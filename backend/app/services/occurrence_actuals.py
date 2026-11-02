"""Actual costs logged against single occurrences of an event (`occurrence_actuals`).

An actual counts only while its occurrence exists: aggregation and calibration match rows to
the expanded, non-cancelled occurrences by exact start instant. A row whose occurrence was
cancelled or moved away stays stored but no longer counts.
"""

import logging
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.event import Event
from app.models.occurrence_actual import OccurrenceActual
from app.repositories.resource_types import resource_key_map
from app.schemas.occurrence_actual import (
    ActualIn,
    ActualOut,
    OccurrenceActualsIn,
    OccurrenceActualsOut,
)
from app.services.recurrence import (
    as_utc,
    expand_occurrences,
    last_started_occurrence,
    reanchor_instants,
)

logger = logging.getLogger(__name__)


class OccurrenceError(Exception):
    """Raised when a time isn't a live occurrence of the event (mapped to HTTP 422)."""


def _live_starts(event: Event, start: datetime, end: datetime) -> set[datetime]:
    """Return the event's live (expanded, not cancelled) occurrence starts in [start, end]."""
    return set(
        expand_occurrences(
            dtstart=event.start_at,
            rrule=event.rrule,
            exdates=event.exdates,
            window_start=start,
            window_end=end,
            tz=event.tz,
        )
    )


def live_actuals(event: Event) -> list[OccurrenceActual]:
    """Return the event's actuals whose occurrence still exists."""
    if not event.actuals:
        return []
    starts = [as_utc(a.occurrence_start) for a in event.actuals]
    live = _live_starts(event, min(starts), max(starts))
    return [a for a in event.actuals if as_utc(a.occurrence_start) in live]


def actuals_by_occurrence(
    event: Event, key_map: dict[int, str]
) -> dict[datetime, dict[str, Decimal]]:
    """Index the event's actuals by occurrence start (UTC), then by resource key."""
    index: dict[datetime, dict[str, Decimal]] = defaultdict(dict)
    for actual in event.actuals:
        key = key_map[actual.resource_type_id]
        index[as_utc(actual.occurrence_start)][key] = actual.actual_amount
    return index


def get_occurrence_actuals(
    db: Session, event: Event, occurrence_start: datetime
) -> OccurrenceActualsOut:
    """Return the actuals logged for one live occurrence of the event."""
    instant = _require_occurrence(event, occurrence_start)
    return _actuals_out(event, instant, resource_key_map(db))


def set_occurrence_actuals(
    db: Session, event: Event, payload: OccurrenceActualsIn
) -> OccurrenceActualsOut:
    """Replace the actuals of one live occurrence; a resource left out is cleared."""
    instant = _require_occurrence(event, payload.occurrence_start)
    _replace(db, event, instant, payload.actuals)
    db.commit()
    db.refresh(event)
    return _actuals_out(event, instant, resource_key_map(db))


def restore_event_actuals(db: Session, event: Event, actuals: list[ActualIn]) -> None:
    """Give event-wide actuals (from an older CSV export) to one occurrence.

    The 1.4 migration's rule: a one-off event's go on its start, a series' on its last live
    occurrence started by the event's last save (`updated_at`), else on its first one.
    """
    instant = as_utc(event.start_at)
    if event.rrule is not None:
        latest = last_started_occurrence(
            dtstart=event.start_at,
            rrule=event.rrule,
            exdates=event.exdates,
            tz=event.tz,
            as_of=event.updated_at,
        )
        instant = latest or instant
    _replace(db, event, instant, actuals)
    db.commit()


def move_single_event_actuals(event: Event, new_start: datetime) -> None:
    """Keep a one-off event's actuals on its only occurrence when its start moves."""
    old, new = as_utc(event.start_at), as_utc(new_start)
    _move(event, lambda instant: new if instant == old else instant)


def reanchor_actuals(event: Event, tz: str) -> None:
    """Move a series' actuals onto its occurrences expanded in zone `tz`, as its EXDATEs move."""
    if event.rrule is None or not event.actuals:
        return
    moved = reanchor_instants(
        dtstart=event.start_at,
        rrule=event.rrule,
        instants=[a.occurrence_start for a in event.actuals],
        tz=tz,
    )
    if moved is None:
        logger.warning("Kept the actuals of event %s in place: its rule doesn't parse", event.id)
        return
    _move(event, lambda instant: moved[instant])


def move_actuals_by_map(event: Event, moved: dict[datetime, datetime]) -> None:
    """Move the event's actuals using a precomputed {old instant -> new instant} map.

    Each actual's occurrence start must be a key in `moved`. Used when a series' start shifts
    (task 3.5), where the mapping is computed once alongside the cancelled dates.
    """
    _move(event, lambda instant: moved[instant])


def _require_occurrence(event: Event, occurrence_start: datetime) -> datetime:
    """Return the occurrence start as UTC, or raise if it isn't a live occurrence."""
    instant = as_utc(occurrence_start)
    if instant not in _live_starts(event, instant, instant):
        raise OccurrenceError("No occurrence of this event starts at that time")
    return instant


def _actuals_at(event: Event, instant: datetime) -> list[OccurrenceActual]:
    return [a for a in event.actuals if as_utc(a.occurrence_start) == instant]


def _actuals_out(event: Event, instant: datetime, key_map: dict[int, str]) -> OccurrenceActualsOut:
    actuals = [
        ActualOut(resource_key=key_map[a.resource_type_id], actual_amount=a.actual_amount)
        for a in _actuals_at(event, instant)
    ]
    actuals.sort(key=lambda a: a.resource_key)
    return OccurrenceActualsOut(event_id=event.id, occurrence_start=instant, actuals=actuals)


def _replace(db: Session, event: Event, instant: datetime, actuals: Iterable[ActualIn]) -> None:
    """Make `actuals` the occurrence's complete set, updating existing rows in place."""
    key_map = resource_key_map(db)
    wanted = {a.resource_key: a.actual_amount for a in actuals}
    for row in _actuals_at(event, instant):
        amount = wanted.pop(key_map[row.resource_type_id], None)
        if amount is None:
            event.actuals.remove(row)
        else:
            row.actual_amount = amount
    type_ids = {key: type_id for type_id, key in key_map.items()}
    for key, amount in wanted.items():
        event.actuals.append(
            OccurrenceActual(
                occurrence_start=instant, resource_type_id=type_ids[key], actual_amount=amount
            )
        )


def _move(event: Event, target: Callable[[datetime], datetime]) -> None:
    """Move each actual to target(its occurrence start); if two would share a key, move none."""
    finals = [(target(as_utc(a.occurrence_start)), a.resource_type_id) for a in event.actuals]
    if len(set(finals)) != len(finals):
        logger.warning(
            "Kept the actuals of event %s in place: two would land on one occurrence", event.id
        )
        return
    for actual, (start, _) in zip(event.actuals, finals, strict=True):
        if start != as_utc(actual.occurrence_start):
            actual.occurrence_start = start
