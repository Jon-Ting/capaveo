"""Parse an uploaded CSV (export format) into events for the current user.

Untrusted input: every field is validated, rows are validated independently, and a
malformed row is skipped with a reason rather than partially imported.
"""

import csv
import io
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tag import Tag
from app.schemas.event import CostIn, EventCreate
from app.schemas.occurrence_actual import ActualIn
from app.services.csv_export import CSV_HEADERS, unescape_cell
from app.services.events import ValidationError, create_event
from app.services.occurrence_actuals import restore_event_actuals

logger = logging.getLogger(__name__)

# Guardrails against oversized uploads.
MAX_BYTES = 1_000_000  # 1 MB
MAX_ROWS = 5_000


class CsvImportError(Exception):
    """Raised for a whole-file problem (bad headers, too large) -> HTTP 400."""


@dataclass
class RowError:
    row: int
    reason: str


@dataclass
class ImportSummary:
    imported: int = 0
    skipped: int = 0
    errors: list[RowError] = field(default_factory=list)


def _decimal(raw: str, field_name: str) -> Decimal:
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(f"invalid {field_name}: {raw!r}") from exc


def _datetime(raw: str, field_name: str) -> datetime:
    try:
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(f"invalid {field_name}: {raw!r}") from exc


def _costs_from_row(row: dict[str, str]) -> list[CostIn]:
    """Build energy/money estimate inputs from a row; blank amounts are omitted."""
    costs: list[CostIn] = []
    for key in ("energy", "money"):
        est = (row.get(f"{key}_estimated") or "").strip()
        if est:
            costs.append(
                CostIn(resource_key=key, estimated_amount=_decimal(est, f"{key}_estimated"))
            )
    return costs


def _actuals_from_row(row: dict[str, str]) -> list[ActualIn]:
    """Build energy/money actual inputs from a row; blank amounts are omitted."""
    actuals: list[ActualIn] = []
    for key in ("energy", "money"):
        act = (row.get(f"{key}_actual") or "").strip()
        if act:
            actuals.append(ActualIn(resource_key=key, actual_amount=_decimal(act, f"{key}_actual")))
    return actuals


def _resolve_tag_ids(db: Session, user_id: uuid.UUID, raw_tags: str) -> list[uuid.UUID]:
    """Match user tags by name (creating any that are missing) and return their ids."""
    names = [n.strip() for n in raw_tags.split(";") if n.strip()]
    if not names:
        return []
    existing = {
        t.name: t
        for t in db.scalars(
            select(Tag).where(Tag.user_id == user_id, Tag.name.in_(set(names)))
        ).all()
    }
    ids: list[uuid.UUID] = []
    for name in names:
        tag = existing.get(name)
        if tag is None:
            tag = Tag(user_id=user_id, name=name)
            db.add(tag)
            db.flush()  # assign id without committing the whole import
            existing[name] = tag
        ids.append(tag.id)
    return ids


def _event_from_row(db: Session, user_id: uuid.UUID, row: dict[str, str]) -> EventCreate:
    """Validate a single row into an EventCreate (raises ValidationError on bad input)."""
    # Undo the export's formula escape on the raw cell, before trimming whitespace.
    title = unescape_cell(row.get("title") or "").strip()
    if not title:
        raise ValidationError("title is required")
    rrule = (row.get("rrule") or "").strip() or None
    return EventCreate(
        title=title,
        description=unescape_cell(row.get("description") or "").strip() or None,
        start_at=_datetime((row.get("start_at") or "").strip(), "start_at"),
        end_at=_datetime((row.get("end_at") or "").strip(), "end_at"),
        all_day=(row.get("all_day") or "").strip().lower() in ("true", "1", "yes"),
        # Validated by EventCreate; a blank cell means the importing user's zone.
        tz=(row.get("tz") or "").strip() or None,
        rrule=rrule,
        costs=_costs_from_row(row),
        tag_ids=_resolve_tag_ids(db, user_id, unescape_cell(row.get("tags") or "")),
    )


def import_events_from_csv(
    db: Session, user_id: uuid.UUID, text: str, *, default_tz: str
) -> ImportSummary:
    """Import events from CSV text. One row per event; bad rows are skipped with a reason.

    duration_hours in the file is informational; start_at/end_at define the event. A row's
    actuals go on one occurrence (see restore_event_actuals).
    """
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise CsvImportError(f"CSV exceeds the {MAX_BYTES}-byte limit")

    reader = csv.DictReader(io.StringIO(text))
    headers = set(reader.fieldnames or [])
    required = set(CSV_HEADERS) - {"duration_hours"}  # duration is derived, not required
    missing = required - headers
    if missing:
        raise CsvImportError(f"CSV is missing required columns: {', '.join(sorted(missing))}")

    summary = ImportSummary()
    for i, row in enumerate(reader, start=1):  # row 1 = first data row
        if i > MAX_ROWS:
            raise CsvImportError(f"CSV exceeds the {MAX_ROWS}-row limit")
        try:
            # Validate the whole row before anything is saved.
            payload = _event_from_row(db, user_id, row)
            actuals = _actuals_from_row(row)
            event = create_event(db, user_id, payload, default_tz=default_tz)
            if actuals:
                restore_event_actuals(db, event, actuals)
            summary.imported += 1
        except (ValidationError, ValueError) as exc:
            db.rollback()  # discard the partial row (including any flushed tags)
            summary.skipped += 1
            summary.errors.append(RowError(row=i, reason=str(exc)))
    return summary
