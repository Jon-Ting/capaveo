"""Flatten a user's events (with costs and tags) into CSV text."""

import csv
import io
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models.event import Event
from app.repositories.resource_types import resource_key_map
from app.services.recurrence import as_utc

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

# A text cell starting with one of these runs as a formula in Excel, Sheets or LibreOffice
# (OWASP CSV Injection). The last four are the full-width forms of = + - @.
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")
# Text already starting with ' is escaped too, so unescape_cell can undo the escape exactly.
_ESCAPED_STARTS = (*_FORMULA_STARTS, "'")


def escape_cell(text: str) -> str:
    """Prefix ' to text a spreadsheet would run as a formula; unescape_cell reverses it."""
    return "'" + text if text.startswith(_ESCAPED_STARTS) else text


def unescape_cell(text: str) -> str:
    """Undo escape_cell: drop one leading ' that guards a formula character or another '."""
    return text[1:] if text.startswith("'") and text[1:].startswith(_ESCAPED_STARTS) else text


def _estimate(costs, key_map, key: str) -> str:
    """Return the estimated amount for a resource key, or ''."""
    for c in costs:
        if key_map.get(c.resource_type_id) == key:
            return str(c.estimated_amount)
    return ""


def _one_off_actuals(event: Event, key_map: dict[int, str]) -> dict[str, str]:
    """A one-off event's logged actuals by resource key.

    A series' actuals belong to single occurrences and don't fit one row per event, so they
    are left out (a full backup format is task 6.3).
    """
    if event.rrule is not None:
        return {}
    start = as_utc(event.start_at)
    return {
        key_map[a.resource_type_id]: str(a.actual_amount)
        for a in event.actuals
        if as_utc(a.occurrence_start) == start
    }


def events_to_csv(db: Session, events: Sequence[Event]) -> str:
    """Serialize events to CSV: one row per event, costs as columns, free text escaped."""
    key_map = resource_key_map(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADERS)
    for e in events:
        duration_hours = round((e.end_at - e.start_at).total_seconds() / 3600.0, 4)
        actuals = _one_off_actuals(e, key_map)
        writer.writerow(
            [
                escape_cell(e.title),
                escape_cell(e.description or ""),
                e.start_at.isoformat(),
                e.end_at.isoformat(),
                e.all_day,
                e.tz,
                e.rrule or "",
                duration_hours,
                _estimate(e.costs, key_map, "energy"),
                actuals.get("energy", ""),
                _estimate(e.costs, key_map, "money"),
                actuals.get("money", ""),
                escape_cell(";".join(sorted(t.name for t in e.tags))),
            ]
        )
    return buf.getvalue()
