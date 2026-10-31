"""Calibration analytics route: estimation bias per resource and per tag."""

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.db import get_db
from app.models.user import User
from app.repositories.events import list_events
from app.schemas.calibration import CalibrationReportOut
from app.services.calibration import calibrate_for_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/calibration", tags=["calibration"])


@router.get("", response_model=CalibrationReportOut)
def get_calibration(
    start: datetime | None = None,
    end: datetime | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> CalibrationReportOut:
    """Estimation bias for the current user, per resource and per tag (by occurrence start)."""
    if start is not None and end is not None and end < start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="end must be after start"
        )
    events = list_events(db, user.id)
    return calibrate_for_user(db, events, start, end)
