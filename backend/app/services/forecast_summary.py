"""Forward capacity forecast built from scheduled events and existing budgets."""

import calendar
import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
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
from app.services.aggregation import aggregate, bucket_key, period_start, shift_period
from app.services.budgets import evaluate_breaches
from app.services.events import expand_event_occurrences
from app.services.recurrence import as_utc

_RESOURCE_KEYS: tuple[ForecastResourceKey, ...] = ("time", "energy", "money")
_NEAR_BUDGET_RATIO = Decimal("0.8")
_HEAVY_BASELINE_RATIO = Decimal("1.2")
_ZERO = Decimal("0")
_DAYS_PER_WEEK = Decimal("7")
# Complete past periods (since the user's first event) needed before a baseline
# is trustworthy. Below this the forecast shows a neutral "building" state rather
# than comparing against a thin, misleading average.
_MIN_BASELINE_PERIODS = 4
# How many complete past periods the baseline averages over, independent of how
# many future periods the client asked for.
_BASELINE_LOOKBACK = 8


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
    sustainable_weekly_energy: Decimal | None = None,
    now: datetime | None = None,
) -> ForecastSummary:
    """Project the current and upcoming local periods in zone `tz` against budgets or history.

    The window starts with the *current* period (so "today"/"this week" appear), counting
    only load scheduled from `now` onward in it. The baseline is the mean of complete past
    periods, and only once at least `_MIN_BASELINE_PERIODS` such periods exist since the
    user's first event; until then non-budget signals read as a neutral "building" state.

    Energy precedence when assessing a period: an energy budget wins; failing that, the
    user's `sustainable_weekly_energy` target (scaled to the period length — ÷7 per day,
    ×days-in-month per month) if set; failing that, the recent-average baseline.
    """
    as_of = as_utc(now or _utc_now())
    forecast_start = period_start(as_of, granularity, tz)
    forecast_starts = _period_starts(forecast_start, granularity, periods + 1, tz)
    forecast_end = forecast_starts[-1]
    history_start = shift_period(forecast_start, granularity, -_BASELINE_LOOKBACK, tz)
    history_starts = _period_starts(history_start, granularity, _BASELINE_LOOKBACK, tz)

    events = list_events(db, user_id)
    occurrences = expand_event_occurrences(db, events, history_start, forecast_end)
    # Recurrence expansion includes both endpoints; forecasts are deliberately
    # half-open to avoid a terminal-boundary event becoming an N+1 period.
    occurrences = [
        occurrence
        for occurrence in occurrences
        if history_start <= as_utc(occurrence.start_at) < forecast_end
    ]
    # Complete past periods feed the baseline. The current period is projected, but
    # its load is counted only from `now` on, so earlier-today/earlier-this-week
    # events that have already happened don't inflate the forecast.
    historic_occurrences = [
        occurrence for occurrence in occurrences if as_utc(occurrence.start_at) < forecast_start
    ]
    future_occurrences = [
        occurrence for occurrence in occurrences if as_utc(occurrence.start_at) >= as_of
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
    history_periods = _complete_history_periods(events, forecast_start, granularity, tz)
    baseline = (
        _baseline(historic_buckets, history_periods)
        if history_periods >= _MIN_BASELINE_PERIODS
        else None
    )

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
                assessments=_assess(
                    bucket,
                    applicable_budgets,
                    key_map,
                    baseline,
                    sustainable_energy=_scaled_sustainable_energy(
                        sustainable_weekly_energy, granularity, bucket.period
                    ),
                ),
                breaches=breaches_by_period[bucket.period],
            )
            for bucket in future_buckets
        ],
    )


def _scaled_sustainable_energy(
    weekly: Decimal | None, granularity: ForecastGranularity, period: str
) -> Decimal | None:
    """Scale a weekly sustainable energy target to one period, or None if unset.

    Weekly granularity uses the level as-is; a day gets a seventh of it; a month gets it
    multiplied by that calendar month's day count, so the weekly rate is preserved.
    """
    if weekly is None:
        return None
    if granularity == "week":
        return weekly
    if granularity == "day":
        return weekly / _DAYS_PER_WEEK
    year, month = (int(part) for part in period.split("-"))
    days_in_month = Decimal(calendar.monthrange(year, month)[1])
    return weekly * days_in_month / _DAYS_PER_WEEK


def _complete_history_periods(
    events: Sequence, forecast_start: datetime, granularity: ForecastGranularity, tz: str
) -> int:
    """Count complete past local periods between the user's first event and the current one."""
    first_start = min((as_utc(event.start_at) for event in events), default=None)
    if first_start is None or first_start >= forecast_start:
        return 0
    first_period = period_start(first_start, granularity, tz)
    count = 0
    cursor = first_period
    while cursor < forecast_start:
        count += 1
        cursor = shift_period(cursor, granularity, 1, tz)
    return count


def _period_starts(
    start: datetime, granularity: ForecastGranularity, count: int, tz: str
) -> list[datetime]:
    """Build `count` consecutive local period starts (as UTC) from an aligned boundary."""
    starts = [start]
    for _ in range(1, count):
        starts.append(shift_period(starts[-1], granularity, 1, tz))
    return starts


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


def _baseline(buckets: list[AggregateBucket], history_periods: int) -> ResourceTotals:
    """Average the complete past periods since the first event (empty ones count as zero).

    Only the trailing `history_periods` densified buckets — those at or after the first
    event's period — are averaged, so a short history isn't diluted by empty periods
    before the user started (the cause of every week reading "heavy").
    """
    window = buckets[-history_periods:] if history_periods else buckets
    count = Decimal(len(window) or 1)
    return ResourceTotals(
        time=sum((bucket.totals.time for bucket in window), _ZERO) / count,
        energy=sum((bucket.totals.energy for bucket in window), _ZERO) / count,
        money=sum((bucket.totals.money for bucket in window), _ZERO) / count,
    )


def _assess(
    bucket: AggregateBucket,
    budgets: Sequence[Budget],
    key_map: dict[int, str],
    baseline: ResourceTotals | None,
    *,
    sustainable_energy: Decimal | None = None,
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
        elif resource_key == "energy" and sustainable_energy is not None:
            # No energy budget, but the user set a sustainable level: compare against it.
            assessments.append(_sustainable_assessment(amount, sustainable_energy))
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


def _sustainable_assessment(amount: Decimal, anchor: Decimal) -> ForecastAssessment:
    """Classify scheduled energy against the user's sustainable level (scaled to the period).

    Restorative (negative) energy stays restorative; otherwise the load reads "heavy" once
    it reaches the target, and "manageable" below it. A zero target treats any load as heavy.
    """
    if amount < _ZERO:
        status: ForecastStatus = "restorative"
    elif anchor <= _ZERO:
        status = "heavy" if amount > _ZERO else "manageable"
    else:
        status = "heavy" if amount >= anchor else "manageable"
    return ForecastAssessment(
        resource_key="energy",
        status=status,
        basis="sustainable",
        amount=amount,
        anchor=anchor,
    )


def _baseline_assessment(
    resource_key: ForecastResourceKey, amount: Decimal, baseline: ResourceTotals | None
) -> ForecastAssessment:
    """Classify one amount against the recent mean when no global budget exists."""
    if baseline is None:
        # Not enough complete past periods yet: show a neutral "building the baseline"
        # signal rather than an alarming one, while still honouring restorative energy.
        return ForecastAssessment(
            resource_key=resource_key,
            status="restorative" if resource_key == "energy" and amount < _ZERO else "building",
            basis="building",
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
