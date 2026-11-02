"""Parse an uploaded CSV backup (export format) into events, tags and budgets.

Untrusted input: every field is validated, rows are validated independently, and a malformed
row is skipped with a reason rather than partially imported. The file has up to three sections
(events, then ``# TAGS``, then ``# BUDGETS``); see the 6.3 design section. Tags import first so
events and budgets can reference them, and a row carrying an ``id`` of an event the user already
owns updates it in place instead of creating a duplicate.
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

from app.models.budget import Budget
from app.models.event import Event
from app.models.tag import Tag
from app.repositories.resource_types import resource_type_by_key
from app.schemas.budget import BudgetCreate
from app.schemas.event import CostIn, EventCreate
from app.schemas.occurrence_actual import ActualIn
from app.schemas.tag import TagCreate
from app.services.csv_export import (
    BUDGETS_MARKER,
    CSV_HEADERS,
    TAGS_MARKER,
    unescape_cell,
)
from app.services.events import (
    ValidationError,
    _apply_costs,
    _resolve_tags,
    _validated_rrule,
    create_event,
)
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


def _split_sections(text: str) -> dict[str, str]:
    """Split the backup into its event / tag / budget sections by their marker lines.

    The leading section (no marker) is the events CSV; ``# TAGS`` and ``# BUDGETS`` lines
    start the others. Blank separator lines are dropped from each section's text.
    """
    sections = {"events": [], "tags": [], "budgets": []}
    current = "events"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped == TAGS_MARKER:
            current = "tags"
            continue
        if stripped == BUDGETS_MARKER:
            current = "budgets"
            continue
        if stripped == "" and not sections[current]:
            continue  # skip blank separator lines before a section's header
        sections[current].append(line)
    return {name: "\n".join(lines) for name, lines in sections.items()}


# --- Tags section -------------------------------------------------------------------------


def _import_tags(db: Session, user_id: uuid.UUID, text: str, summary: ImportSummary) -> None:
    """Create any tags the user doesn't already have; leave existing tags untouched."""
    if not text.strip():
        return
    reader = csv.DictReader(io.StringIO(text))
    if set(reader.fieldnames or []) < {"name"}:
        return  # no usable tag header; skip the section rather than fail the whole file
    existing = {t.name for t in db.scalars(select(Tag).where(Tag.user_id == user_id)).all()}
    for i, row in enumerate(reader, start=1):
        try:
            payload = _tag_from_row(row)
        except (ValidationError, ValueError) as exc:
            summary.skipped += 1
            summary.errors.append(RowError(row=i, reason=f"tag: {exc}"))
            continue
        if payload.name in existing:
            continue
        db.add(
            Tag(
                user_id=user_id,
                name=payload.name,
                color=payload.color or "#888888",
                kind=payload.kind,
                default_energy=payload.default_energy,
                default_money=payload.default_money,
            )
        )
        existing.add(payload.name)
    db.commit()


def _tag_from_row(row: dict[str, str]) -> TagCreate:
    name = unescape_cell(row.get("name") or "").strip()
    if not name:
        raise ValidationError("name is required")
    return TagCreate(
        name=name,
        color=(row.get("color") or "").strip() or None,
        kind=(row.get("kind") or "").strip() or "general",
        default_energy=_opt_decimal(row.get("default_energy"), "default_energy"),
        default_money=_opt_decimal(row.get("default_money"), "default_money"),
    )


def _opt_decimal(raw: str | None, field_name: str) -> Decimal | None:
    value = (raw or "").strip()
    return _decimal(value, field_name) if value else None


# --- Events section -----------------------------------------------------------------------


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


def _owned_event_for_id(db: Session, user_id: uuid.UUID, raw_id: str) -> Event | None:
    """Return the user's event matching a UUID id cell, or None (blank/junk/unknown id)."""
    raw = (raw_id or "").strip()
    if not raw:
        return None
    try:
        event_id = uuid.UUID(raw)
    except ValueError:
        return None  # junk id -> treat as "no id" (create a new event)
    return db.scalars(select(Event).where(Event.id == event_id, Event.user_id == user_id)).first()


def _apply_event(db: Session, event: Event, payload: EventCreate, exdates: str | None) -> None:
    """Overwrite an existing event's fields from a backup row (idempotent restore)."""
    event.title = payload.title
    event.description = payload.description
    event.start_at = payload.start_at
    event.end_at = payload.end_at
    event.all_day = payload.all_day
    event.tz = payload.tz or event.tz
    event.rrule = _validated_rrule(payload.rrule, payload.start_at)
    event.exdates = exdates
    _apply_costs(db, event, payload.costs)
    event.tags = _resolve_tags(db, event.user_id, payload.tag_ids)


def _import_event_row(
    db: Session, user_id: uuid.UUID, row: dict[str, str], *, default_tz: str
) -> None:
    """Create or update one event from a backup row, then restore its actuals."""
    payload = _event_from_row(db, user_id, row)
    actuals = _actuals_from_row(row)
    exdates = unescape_cell(row.get("exdates") or "").strip() or None
    existing = _owned_event_for_id(db, user_id, row.get("id") or "")
    if existing is None:
        event = create_event(db, user_id, payload, default_tz=default_tz)
        event.exdates = exdates
        db.commit()
        db.refresh(event)
    else:
        _apply_event(db, existing, payload, exdates)
        db.commit()
        db.refresh(existing)
        event = existing
    if actuals:
        restore_event_actuals(db, event, actuals)


def _import_events(
    db: Session, user_id: uuid.UUID, text: str, summary: ImportSummary, *, default_tz: str
) -> None:
    reader = csv.DictReader(io.StringIO(text))
    headers = set(reader.fieldnames or [])
    required = set(CSV_HEADERS) - {"id", "exdates", "duration_hours"}  # derived/optional
    missing = required - headers
    if missing:
        raise CsvImportError(f"CSV is missing required columns: {', '.join(sorted(missing))}")

    for i, row in enumerate(reader, start=1):  # row 1 = first data row
        if i > MAX_ROWS:
            raise CsvImportError(f"CSV exceeds the {MAX_ROWS}-row limit")
        try:
            # Validate the whole row before anything is saved.
            _import_event_row(db, user_id, row, default_tz=default_tz)
            summary.imported += 1
        except (ValidationError, ValueError) as exc:
            db.rollback()  # discard the partial row (including any flushed tags)
            summary.skipped += 1
            summary.errors.append(RowError(row=i, reason=str(exc)))


# --- Budgets section ----------------------------------------------------------------------


def _import_budgets(db: Session, user_id: uuid.UUID, text: str, summary: ImportSummary) -> None:
    """Upsert budgets by their unique scope (resource, granularity, tag)."""
    if not text.strip():
        return
    reader = csv.DictReader(io.StringIO(text))
    if set(reader.fieldnames or []) < {"resource_key", "granularity", "limit_amount"}:
        return  # no usable budget header; skip the section
    tags_by_name = {
        t.name: t.id for t in db.scalars(select(Tag).where(Tag.user_id == user_id)).all()
    }
    for i, row in enumerate(reader, start=1):
        try:
            _import_budget_row(db, user_id, row, tags_by_name)
        except (ValidationError, ValueError) as exc:
            db.rollback()
            summary.skipped += 1
            summary.errors.append(RowError(row=i, reason=f"budget: {exc}"))


def _import_budget_row(
    db: Session, user_id: uuid.UUID, row: dict[str, str], tags_by_name: dict[str, uuid.UUID]
) -> None:
    tag_name = unescape_cell(row.get("tag") or "").strip()
    tag_id = None
    if tag_name:
        tag_id = tags_by_name.get(tag_name)
        if tag_id is None:
            raise ValidationError(f"unknown tag: {tag_name!r}")
    payload = BudgetCreate(
        resource_key=(row.get("resource_key") or "").strip(),
        granularity=(row.get("granularity") or "").strip(),
        limit_amount=_decimal((row.get("limit_amount") or "").strip(), "limit_amount"),
        tag_id=tag_id,
    )
    rt = resource_type_by_key(db, payload.resource_key)
    if rt is None:
        raise ValidationError(f"unknown resource key: {payload.resource_key!r}")
    existing = db.scalars(
        select(Budget).where(
            Budget.user_id == user_id,
            Budget.resource_type_id == rt.id,
            Budget.granularity == payload.granularity,
            Budget.tag_id == tag_id,
        )
    ).first()
    if existing is None:
        db.add(
            Budget(
                user_id=user_id,
                resource_type_id=rt.id,
                granularity=payload.granularity,
                limit_amount=payload.limit_amount,
                tag_id=tag_id,
            )
        )
    else:
        existing.limit_amount = payload.limit_amount
    db.commit()


def import_events_from_csv(
    db: Session, user_id: uuid.UUID, text: str, *, default_tz: str
) -> ImportSummary:
    """Import a CSV backup: tags, then events, then budgets. Bad rows skip with a reason.

    Event ids make re-import idempotent (a known id updates, a blank/unknown one creates), so
    re-importing a backup doesn't duplicate events. duration_hours is informational;
    start_at/end_at define the event. A row's actuals go on one occurrence
    (see restore_event_actuals).
    """
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise CsvImportError(f"CSV exceeds the {MAX_BYTES}-byte limit")

    sections = _split_sections(text)
    summary = ImportSummary()
    _import_tags(db, user_id, sections["tags"], summary)
    _import_events(db, user_id, sections["events"], summary, default_tz=default_tz)
    _import_budgets(db, user_id, sections["budgets"], summary)
    return summary
