"""Aggregation route: per-period resource totals across a date window."""

import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.db import get_db
from app.models.user import User
from app.repositories.events import list_events
from app.schemas.aggregate import AggregateBucket
from app.services.aggregation import aggregate, apply_rolling
from app.services.events import expand_event_occurrences

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/aggregates", tags=["aggregates"])


@router.get("", response_model=list[AggregateBucket])
def get_aggregates(
    start: datetime,
    end: datetime,
    granularity: Literal["day", "week", "month", "year"] = "week",
    group_by: Literal["tag"] | None = Query(default=None),
    rolling_window: int | None = Query(default=None, ge=1, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AggregateBucket]:
    """Sum time/energy/money per period; optionally break down by tag or add rolling totals."""
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="end must be after start"
        )
    events = list_events(db, user.id)
    occurrences = expand_event_occurrences(db, events, start, end)
    buckets = aggregate(occurrences, granularity, group_by_tag=(group_by == "tag"))
    if rolling_window is not None:
        buckets = apply_rolling(buckets, rolling_window)
    return buckets
