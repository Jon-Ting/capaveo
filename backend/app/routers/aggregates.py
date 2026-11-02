"""Aggregation route: per-period resource totals across a date window."""

import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.db import get_db
from app.models.user import User
from app.repositories.budgets import list_budgets
from app.repositories.events import list_events
from app.repositories.resource_types import resource_key_map
from app.schemas.aggregate import AggregateBucket
from app.schemas.forecast import ForecastSummary
from app.schemas.people_load import PeopleLoadReport
from app.services.aggregation import PeriodRangeError, build_aggregates
from app.services.budgets import evaluate_breaches
from app.services.events import expand_event_occurrences
from app.services.forecast_summary import build_forecast_summary
from app.services.people_load import people_load

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/aggregates", tags=["aggregates"])


@router.get("", response_model=list[AggregateBucket])
def get_aggregates(
    start: datetime,
    end: datetime,
    granularity: Literal["day", "week", "month", "year"] = "week",
    group_by: Literal["tag"] | None = Query(default=None),
    rolling_window: int | None = Query(default=None, ge=1, le=365),
    include_breaches: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AggregateBucket]:
    """Sum time/energy/money for every period of the user's zone in [start, end), empty ones
    as zeros; optionally break down by tag, add rolling averages, or flag budget breaches."""
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="end must be after start"
        )
    # Tag-scoped budgets need the per-tag breakdown to evaluate against.
    budgets = list_budgets(db, user.id) if include_breaches else []
    need_tags = group_by == "tag" or any(b.tag_id is not None for b in budgets)
    try:
        buckets = build_aggregates(
            db,
            user.id,
            start,
            end,
            granularity,
            tz=user.timezone,
            group_by_tag=need_tags,
            rolling_window=rolling_window,
        )
    except PeriodRangeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if include_breaches and budgets:
        _attach_breaches(buckets, budgets, granularity, resource_key_map(db))
    # Suppress the by_tag breakdown if it was only computed for breach evaluation.
    if need_tags and group_by != "tag":
        for b in buckets:
            b.by_tag = None
    return buckets


@router.get("/people-load", response_model=PeopleLoadReport)
def get_people_load(
    start: datetime,
    end: datetime,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PeopleLoadReport:
    """Rank people-category tags by the resources they consume over the window."""
    if end < start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="end must be after start"
        )
    events = list_events(db, user.id)
    occurrences = expand_event_occurrences(db, events, start, end)
    return people_load(occurrences)


@router.get("/forecast", response_model=ForecastSummary)
def get_forecast(
    granularity: Literal["day", "week", "month"] = "week",
    periods: int = Query(default=8, ge=1, le=52),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ForecastSummary:
    """Project upcoming full local periods against budgets or the user's recent baseline."""
    return build_forecast_summary(
        db,
        user.id,
        granularity,
        periods,
        tz=user.timezone,
        sustainable_weekly_energy=user.sustainable_weekly_energy,
    )


def _attach_breaches(buckets, budgets, granularity, key_map) -> None:
    """Group flat breach markers by period and attach them to their buckets."""
    markers = evaluate_breaches(buckets, budgets, granularity, key_map)
    by_period: dict[str, list] = {}
    for m in markers:
        by_period.setdefault(m.period, []).append(m)
    for bucket in buckets:
        bucket.breaches = by_period.get(bucket.period)
