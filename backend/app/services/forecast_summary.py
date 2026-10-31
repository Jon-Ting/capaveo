"""Forward capacity forecast built from scheduled events and existing budgets."""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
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
from app.services.timezones import zone_info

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
    *,
    tz: str,
    now: datetime | None = None,
) -> ForecastSummary:
    """Project the next full local periods in zone `tz` against budgets or recent history."""
    as_of = as_utc(now or _utc_now())
    forecast_start = _next_period_start(as_of, granularity, tz)
    forecast_starts = _period_starts(forecast_start, granularity, periods + 1, tz)
    forecast_end = forecast_starts[-1]
    history_start = _shift_period(forecast_start, granularity, -periods, tz)
    history_starts = _period_starts(history_start, granularity, periods, tz)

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
        aggregate(historic_occurrences, granularity, tz=tz),
        history_starts,
        granularity,
        tz,
        include_tags=False,
    )
    future_buckets = _densify(
        aggregate(future_occurrences, granularity, group_by_tag=need_tags, tz=tz),
        forecast_starts[:-1],
        granularity,
        tz,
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


def _local_midnight(day: date, tz: str) -> datetime:
    """Return the UTC instant at which `day` starts in zone `tz`."""
    # fold=0: if midnight falls in a DST gap, this is the first instant of the day.
    return datetime.combine(day, time(), tzinfo=zone_info(tz)).astimezone(UTC)


def _next_period_start(now: datetime, granularity: ForecastGranularity, tz: str) -> datetime:
    """Return the next full local period's start, keeping `now` when it is exactly on one."""
    today = now.astimezone(zone_info(tz)).date()
    if granularity == "day":
        first_day = today
    elif granularity == "week":
        first_day = today - timedelta(days=today.weekday())
    else:
        first_day = today.replace(day=1)
    start = _local_midnight(first_day, tz)
    return start if now == start else _shift_period(start, granularity, 1, tz)


def _period_starts(
    start: datetime, granularity: ForecastGranularity, count: int, tz: str
) -> list[datetime]:
    """Build `count` consecutive local period starts (as UTC) from an aligned boundary."""
    starts = [start]
    for _ in range(1, count):
        starts.append(_shift_period(starts[-1], granularity, 1, tz))
    return starts


def _shift_period(
    start: datetime, granularity: ForecastGranularity, steps: int, tz: str
) -> datetime:
    """Shift an aligned local boundary by whole periods, by calendar date so DST can't skew it."""
    day = start.astimezone(zone_info(tz)).date()
    if granularity == "day":
        day += timedelta(days=steps)
    elif granularity == "week":
        day += timedelta(weeks=steps)
    else:
        year, month_index = divmod(day.year * 12 + day.month - 1 + steps, 12)
        day = date(year, month_index + 1, 1)
    return _local_midnight(day, tz)


def _densify(
    buckets: list[AggregateBucket],
    starts: list[datetime],
    granularity: ForecastGranularity,
    tz: str,
    *,
    include_tags: bool,
) -> list[AggregateBucket]:
    """Return exactly one aggregate bucket for each requested period, inserting zeros."""
    by_period = {bucket.period: bucket for bucket in buckets}
    result: list[AggregateBucket] = []
    for start in starts:
        period = bucket_key(start, granularity, tz)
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
