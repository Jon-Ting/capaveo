"""Forward capacity forecast built from scheduled events and existing budgets."""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.repositories.budgets import list_budgets
from app.repositories.events import list_events
from app.repositories.resource_types import resource_key_map
from app.schemas.aggregate import AggregateBucket, ResourceTotals
from app.schemas.budget_breach import BreachMarker
from app.schemas.forecast import (
    ForecastAssessment,
    ForecastGranularity,
    ForecastPeriod,
    ForecastResourceKey,
    ForecastStatus,
    ForecastSummary,
)
from app.services.aggregation import aggregate, bucket_key
from app.services.budgets import evaluate_breaches
from app.services.events import expand_event_occurrences
from app.services.recurrence import as_utc

_RESOURCE_KEYS: tuple[ForecastResourceKey, ...] = ("time", "energy", "money")
_NEAR_BUDGET_RATIO = Decimal("0.8")
_HEAVY_BASELINE_RATIO = Decimal("1.2")
_ZERO = Decimal("0")


def _utc_now() -> datetime:
    """Return the current UTC instant; extracted so tests can pin the forecast clock."""
    return datetime.now(UTC)


def build_forecast_summary(
    db: Session,
    user_id: uuid.UUID,
    granularity: ForecastGranularity,
    periods: int,
    now: datetime | None = None,
) -> ForecastSummary:
    """Project the next full periods and compare them with budgets or recent history."""
    as_of = as_utc(now or _utc_now())
    forecast_start = _next_period_start(as_of, granularity)
    forecast_starts = _period_starts(forecast_start, granularity, periods + 1)
    forecast_end = forecast_starts[-1]
    history_start = _shift_period(forecast_start, granularity, -periods)
    history_starts = _period_starts(history_start, granularity, periods)

    events = list_events(db, user_id)
    occurrences = expand_event_occurrences(db, events, history_start, forecast_end)
    # Recurrence expansion includes both endpoints; forecasts are deliberately
    # half-open to avoid a terminal-boundary event becoming an N+1 period.
    occurrences = [
        occurrence
        for occurrence in occurrences
        if history_start <= as_utc(occurrence.start_at) < forecast_end
    ]
    historic_occurrences = [
        occurrence for occurrence in occurrences if as_utc(occurrence.start_at) < forecast_start
    ]
    future_occurrences = [
        occurrence for occurrence in occurrences if as_utc(occurrence.start_at) >= forecast_start
    ]

    budgets = list(list_budgets(db, user_id))
    applicable_budgets = [budget for budget in budgets if budget.granularity == granularity]
    need_tags = any(budget.tag_id is not None for budget in applicable_budgets)
    historic_buckets = _densify(
        aggregate(historic_occurrences, granularity),
        history_starts,
        granularity,
        include_tags=False,
    )
    future_buckets = _densify(
        aggregate(future_occurrences, granularity, group_by_tag=need_tags),
        forecast_starts[:-1],
        granularity,
        include_tags=need_tags,
    )
    baseline = _baseline(historic_buckets)

    key_map = resource_key_map(db)
    breaches_by_period: dict[str, list[BreachMarker]] = defaultdict(list)
    for breach in evaluate_breaches(future_buckets, applicable_budgets, granularity, key_map):
        breaches_by_period[breach.period].append(breach)

    return ForecastSummary(
        granularity=granularity,
        start=forecast_start,
        end=forecast_end,
        baseline=baseline,
        periods=[
            ForecastPeriod(
                period=bucket.period,
                totals=bucket.totals,
                assessments=_assess(bucket, applicable_budgets, key_map, baseline),
                breaches=breaches_by_period[bucket.period],
            )
            for bucket in future_buckets
        ],
    )


def _next_period_start(now: datetime, granularity: ForecastGranularity) -> datetime:
    """Return the next full UTC boundary, retaining it only when `now` is exactly on it."""
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if granularity == "day":
        return day_start if now == day_start else day_start + timedelta(days=1)
    if granularity == "week":
        week_start = day_start - timedelta(days=day_start.weekday())
        return week_start if now == week_start else week_start + timedelta(weeks=1)
    month_start = day_start.replace(day=1)
    return month_start if now == month_start else _shift_period(month_start, "month", 1)


def _period_starts(start: datetime, granularity: ForecastGranularity, count: int) -> list[datetime]:
    """Build `count` consecutive UTC period starts from an already-aligned boundary."""
    starts = [start]
    for _ in range(1, count):
        starts.append(_shift_period(starts[-1], granularity, 1))
    return starts


def _shift_period(start: datetime, granularity: ForecastGranularity, steps: int) -> datetime:
    """Shift an aligned UTC boundary by whole forecast periods."""
    if granularity == "day":
        return start + timedelta(days=steps)
    if granularity == "week":
        return start + timedelta(weeks=steps)
    month_index = start.year * 12 + start.month - 1 + steps
    year, month_index = divmod(month_index, 12)
    return datetime(year, month_index + 1, 1, tzinfo=UTC)


def _densify(
    buckets: list[AggregateBucket],
    starts: list[datetime],
    granularity: ForecastGranularity,
    *,
    include_tags: bool,
) -> list[AggregateBucket]:
    """Return exactly one aggregate bucket for each requested period, inserting zeros."""
    by_period = {bucket.period: bucket for bucket in buckets}
    result: list[AggregateBucket] = []
    for start in starts:
        period = bucket_key(start, granularity)
        result.append(
            by_period.get(
                period,
                AggregateBucket(
                    period=period,
                    totals=_zero_totals(),
                    by_tag=[] if include_tags else None,
                ),
            )
        )
    return result


def _zero_totals() -> ResourceTotals:
    """Return an independent all-zero resource total."""
    return ResourceTotals(time=_ZERO, energy=_ZERO, money=_ZERO)


def _baseline(buckets: list[AggregateBucket]) -> ResourceTotals | None:
    """Average densified historic periods, or None when the entire history is empty."""
    if not buckets or not any(_has_load(bucket.totals) for bucket in buckets):
        return None
    count = Decimal(len(buckets))
    return ResourceTotals(
        time=sum((bucket.totals.time for bucket in buckets), _ZERO) / count,
        energy=sum((bucket.totals.energy for bucket in buckets), _ZERO) / count,
        money=sum((bucket.totals.money for bucket in buckets), _ZERO) / count,
    )


def _has_load(totals: ResourceTotals) -> bool:
    """Tell whether any resource has non-zero scheduled load."""
    return any(_amount(totals, key) != _ZERO for key in _RESOURCE_KEYS)


def _assess(
    bucket: AggregateBucket,
    budgets: Sequence[Budget],
    key_map: dict[int, str],
    baseline: ResourceTotals | None,
) -> list[ForecastAssessment]:
    """Build global baseline/budget signals plus present tag-budget signals for one period."""
    global_budgets: dict[ForecastResourceKey, Budget] = {}
    tag_budgets: list[tuple[ForecastResourceKey, Budget]] = []
    for budget in budgets:
        resource_key = key_map.get(budget.resource_type_id)
        if resource_key not in _RESOURCE_KEYS:
            continue
        if budget.tag_id is None:
            global_budgets[resource_key] = budget
        else:
            tag_budgets.append((resource_key, budget))

    assessments: list[ForecastAssessment] = []
    for resource_key in _RESOURCE_KEYS:
        amount = _amount(bucket.totals, resource_key)
        budget = global_budgets.get(resource_key)
        if budget is not None:
            assessments.append(
                _budget_assessment(resource_key, amount, budget.limit_amount, tag=None)
            )
        else:
            assessments.append(_baseline_assessment(resource_key, amount, baseline))

    for resource_key, budget in tag_budgets:
        tag_name = budget.tag.name
        amount = _tag_amount(bucket, resource_key, tag_name)
        if amount is not None:
            assessments.append(
                _budget_assessment(resource_key, amount, budget.limit_amount, tag=tag_name)
            )
    return assessments


def _amount(totals: ResourceTotals, resource_key: ForecastResourceKey) -> Decimal:
    """Read a resource amount from a totals schema using the validated resource key."""
    return getattr(totals, resource_key)


def _tag_amount(
    bucket: AggregateBucket, resource_key: ForecastResourceKey, tag_name: str
) -> Decimal | None:
    """Return a tag's amount in a bucket, or None if that tag has no occurrence there."""
    for breakdown in bucket.by_tag or []:
        if breakdown.tag == tag_name:
            return _amount(breakdown.totals, resource_key)
    return None


def _budget_assessment(
    resource_key: ForecastResourceKey, amount: Decimal, limit: Decimal, tag: str | None
) -> ForecastAssessment:
    """Classify one amount against a non-negative hard budget."""
    status = _budget_status(resource_key, amount, limit)
    return ForecastAssessment(
        resource_key=resource_key,
        status=status,
        basis="budget",
        tag=tag,
        amount=amount,
        anchor=limit,
    )


def _budget_status(
    resource_key: ForecastResourceKey, amount: Decimal, limit: Decimal
) -> ForecastStatus:
    """Classify budget usage, preserving restorative negative energy."""
    if resource_key == "energy" and amount < _ZERO:
        return "restorative"
    if limit == _ZERO:
        return "over" if amount > _ZERO else "within"
    if amount > limit:
        return "over"
    if amount >= limit * _NEAR_BUDGET_RATIO:
        return "near"
    return "within"


def _baseline_assessment(
    resource_key: ForecastResourceKey, amount: Decimal, baseline: ResourceTotals | None
) -> ForecastAssessment:
    """Classify one amount against the recent mean when no global budget exists."""
    if baseline is None:
        return ForecastAssessment(
            resource_key=resource_key,
            status="restorative" if resource_key == "energy" and amount < _ZERO else "unavailable",
            basis="unavailable",
            amount=amount,
        )

    anchor = _amount(baseline, resource_key)
    if resource_key == "energy" and amount < _ZERO:
        status: ForecastStatus = "restorative"
    elif anchor <= _ZERO:
        status = "heavy" if amount > _ZERO else "manageable"
    else:
        status = "heavy" if amount >= anchor * _HEAVY_BASELINE_RATIO else "manageable"
    return ForecastAssessment(
        resource_key=resource_key,
        status=status,
        basis="baseline",
        amount=amount,
        anchor=anchor,
    )
