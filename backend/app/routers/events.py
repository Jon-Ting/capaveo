"""Event CRUD routes. All operations are scoped to the authenticated user."""

import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.db import get_db
from app.models.tag import Tag
from app.models.user import User
from app.repositories.budgets import list_budgets
from app.repositories.events import get_event, list_events
from app.schemas.event import (
    CancelOccurrenceIn,
    EventCreate,
    EventOut,
    EventUpdate,
    ImportSummaryOut,
    OccurrenceOut,
)
from app.schemas.occurrence_actual import OccurrenceActualsIn, OccurrenceActualsOut
from app.services.csv_export import export_to_csv
from app.services.csv_import import CsvImportError, import_events_from_csv
from app.services.events import (
    ConfirmRequiredError,
    ValidationError,
    cancel_occurrence,
    create_event,
    delete_event,
    expand_event_occurrences,
    serialize_event,
    update_event,
)
from app.services.occurrence_actuals import (
    OccurrenceError,
    get_occurrence_actuals,
    set_occurrence_actuals,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/events", tags=["events"])


def _get_owned_event(db: Session, user: User, event_id: uuid.UUID):
    """Fetch an event owned by the user or raise 404 (never reveal others' rows)."""
    event = get_event(db, user.id, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return event


@router.get("", response_model=list[EventOut])
def list_all(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[EventOut]:
    """List the current user's events."""
    return [serialize_event(db, e) for e in list_events(db, user.id)]


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create(
    payload: EventCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EventOut:
    """Create an event with costs and tags."""
    try:
        event = create_event(db, user.id, payload, default_tz=user.timezone)
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_event(db, event)


@router.get("/export.csv")
def export_csv(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    """Export the user's events, tags and budgets as one CSV backup."""
    tags = db.scalars(select(Tag).where(Tag.user_id == user.id)).all()
    csv_text = export_to_csv(db, list_events(db, user.id), tags, list_budgets(db, user.id))
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="events.csv"'},
    )


@router.post("/import.csv", response_model=ImportSummaryOut)
def import_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ImportSummaryOut:
    """Import events from an uploaded CSV in the export format. Bad rows are skipped."""
    raw = file.file.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="File must be UTF-8 text"
        ) from exc
    try:
        summary = import_events_from_csv(db, user.id, text, default_tz=user.timezone)
    except CsvImportError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ImportSummaryOut(
        imported=summary.imported,
        skipped=summary.skipped,
        errors=[{"row": e.row, "reason": e.reason} for e in summary.errors],
    )


@router.get("/occurrences", response_model=list[OccurrenceOut])
def occurrences(
    start: datetime,
    end: datetime,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[OccurrenceOut]:
    """Expand all of the user's events into occurrences within [start, end]."""
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="end must be after start"
        )
    events = list_events(db, user.id)
    return expand_event_occurrences(db, events, start, end)


@router.get("/{event_id}", response_model=EventOut)
def read(
    event_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EventOut:
    """Fetch a single event."""
    return serialize_event(db, _get_owned_event(db, user, event_id))


@router.put("/{event_id}", response_model=EventOut)
def replace(
    event_id: uuid.UUID,
    payload: EventUpdate,
    drop_series_edits: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EventOut:
    """Replace an event's fields, costs, and tags.

    Moving a series' start shifts its cancelled dates and logged actuals onto the new
    occurrences. If an edit (a changed repeat rule, or a start move that doesn't map cleanly)
    would drop them, the request returns 409 unless ``drop_series_edits`` is set.
    """
    event = _get_owned_event(db, user, event_id)
    try:
        event = update_event(db, event, payload, drop_series_edits=drop_series_edits)
    except ConfirmRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_event(db, event)


@router.post("/{event_id}/cancel-occurrence", response_model=EventOut)
def cancel_one_occurrence(
    event_id: uuid.UUID,
    payload: CancelOccurrenceIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EventOut:
    """Cancel a single occurrence of a recurring event (adds an EXDATE)."""
    event = _get_owned_event(db, user, event_id)
    try:
        event = cancel_occurrence(db, event, payload.occurrence_start)
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_event(db, event)


@router.get("/{event_id}/actuals", response_model=OccurrenceActualsOut)
def read_actuals(
    event_id: uuid.UUID,
    occurrence_start: datetime,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OccurrenceActualsOut:
    """Fetch what one occurrence of an event really cost."""
    event = _get_owned_event(db, user, event_id)
    try:
        return get_occurrence_actuals(db, event, occurrence_start)
    except OccurrenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.put("/{event_id}/actuals", response_model=OccurrenceActualsOut)
def replace_actuals(
    event_id: uuid.UUID,
    payload: OccurrenceActualsIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OccurrenceActualsOut:
    """Replace what one occurrence of an event really cost (a resource left out is cleared)."""
    event = _get_owned_event(db, user, event_id)
    try:
        return set_occurrence_actuals(db, event, payload)
    except OccurrenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    event_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Delete an event."""
    delete_event(db, _get_owned_event(db, user, event_id))
