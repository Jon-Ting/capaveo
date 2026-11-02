"""Flatten a user's events, tags and budgets into a single CSV backup.

The file is one downloadable export with three sections (events, then `# TAGS`, then
`# BUDGETS`), each with its own header row and separated by a blank line. See the 6.3 design
section. Free-text cells are escaped against spreadsheet formula injection.
"""

import csv
import io
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.models.event import Event
from app.models.tag import Tag
from app.repositories.resource_types import resource_key_map
from app.services.recurrence import as_utc

CSV_HEADERS = [
    "id",
    "title",
    "description",
    "start_at",
    "end_at",
    "all_day",
    "tz",
    "rrule",
    "exdates",
    "duration_hours",
    "energy_estimated",
    "energy_actual",
    "money_estimated",
    "money_actual",
    "tags",
]

TAGS_MARKER = "# TAGS"
TAG_HEADERS = ["name", "color", "kind", "default_energy", "default_money"]

BUDGETS_MARKER = "# BUDGETS"
BUDGET_HEADERS = ["resource_key", "granularity", "limit_amount", "tag"]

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
    are left out of its row. On import they are re-anchored onto an occurrence.
    """
    if event.rrule is not None:
        return {}
    start = as_utc(event.start_at)
    return {
        key_map[a.resource_type_id]: str(a.actual_amount)
        for a in event.actuals
        if as_utc(a.occurrence_start) == start
    }


def _event_row(event: Event, key_map: dict[int, str]) -> list:
    duration_hours = round((event.end_at - event.start_at).total_seconds() / 3600.0, 4)
    actuals = _one_off_actuals(event, key_map)
    return [
        str(event.id),
        escape_cell(event.title),
        escape_cell(event.description or ""),
        event.start_at.isoformat(),
        event.end_at.isoformat(),
        event.all_day,
        event.tz,
        event.rrule or "",
        escape_cell(event.exdates or ""),
        duration_hours,
        _estimate(event.costs, key_map, "energy"),
        actuals.get("energy", ""),
        _estimate(event.costs, key_map, "money"),
        actuals.get("money", ""),
        escape_cell(";".join(sorted(t.name for t in event.tags))),
    ]


def _tag_row(tag: Tag) -> list:
    return [
        escape_cell(tag.name),
        tag.color,
        tag.kind or "",
        "" if tag.default_energy is None else str(tag.default_energy),
        "" if tag.default_money is None else str(tag.default_money),
    ]


def _budget_row(budget: Budget, key_map: dict[int, str], tag_names: dict) -> list:
    return [
        key_map.get(budget.resource_type_id, ""),
        budget.granularity,
        str(budget.limit_amount),
        escape_cell(tag_names.get(budget.tag_id, "") if budget.tag_id else ""),
    ]


def export_to_csv(
    db: Session, events: Sequence[Event], tags: Sequence[Tag], budgets: Sequence[Budget]
) -> str:
    """Serialize events, tags and budgets to one multi-section CSV backup.

    All of the user's tags are exported (even unused ones) so the backup recreates them
    faithfully; events and budgets reference them by name.
    """
    key_map = resource_key_map(db)
    tags = sorted(tags, key=lambda t: t.name)
    tag_names = {t.id: t.name for t in tags}

    buf = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow(CSV_HEADERS)
    for e in events:
        writer.writerow(_event_row(e, key_map))

    writer.writerow([])
    writer.writerow([TAGS_MARKER])
    writer.writerow(TAG_HEADERS)
    for t in tags:
        writer.writerow(_tag_row(t))

    writer.writerow([])
    writer.writerow([BUDGETS_MARKER])
    writer.writerow(BUDGET_HEADERS)
    for b in budgets:
        writer.writerow(_budget_row(b, key_map, tag_names))

    return buf.getvalue()
