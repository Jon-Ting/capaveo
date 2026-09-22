"""Flatten a user's events (with costs and tags) into CSV text."""

import csv
import io
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models.event import Event
from app.repositories.resource_types import resource_key_map

CSV_HEADERS = [
    "title",
    "description",
    "start_at",
    "end_at",
    "all_day",
    "tz",
    "rrule",
    "duration_hours",
    "energy_estimated",
    "energy_actual",
    "money_estimated",
    "money_actual",
    "tags",
]


def _cost(costs, key_map, key: str, field: str) -> str:
    """Return the estimated/actual amount for a resource key, or ''."""
    for c in costs:
        if key_map.get(c.resource_type_id) == key:
            val = getattr(c, field)
            return "" if val is None else str(val)
    return ""


def events_to_csv(db: Session, events: Sequence[Event]) -> str:
    """Serialize events to CSV. One row per event; costs are flattened to columns."""
    key_map = resource_key_map(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADERS)
    for e in events:
        duration_hours = round((e.end_at - e.start_at).total_seconds() / 3600.0, 4)
        writer.writerow(
            [
                e.title,
                e.description or "",
                e.start_at.isoformat(),
                e.end_at.isoformat(),
                e.all_day,
                e.tz,
                e.rrule or "",
                duration_hours,
                _cost(e.costs, key_map, "energy", "estimated_amount"),
                _cost(e.costs, key_map, "energy", "actual_amount"),
                _cost(e.costs, key_map, "money", "estimated_amount"),
                _cost(e.costs, key_map, "money", "actual_amount"),
                ";".join(sorted(t.name for t in e.tags)),
            ]
        )
    return buf.getvalue()
