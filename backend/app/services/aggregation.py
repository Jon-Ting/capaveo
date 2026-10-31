"""Aggregate event occurrences into per-period resource totals."""

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.repositories.events import list_events
from app.schemas.aggregate import (
    ActualTotals,
    AggregateBucket,
    ResourceTotals,
    ResourceVariance,
    TagBreakdown,
)
from app.schemas.event import OccurrenceOut
from app.services.events import expand_event_occurrences
from app.services.recurrence import as_utc
from app.services.timezones import DEFAULT_ZONE, zone_info

Granularity = str  # one of: day, week, month, year
VALID_GRANULARITIES = ("day", "week", "month", "year")

# User-entered resources that carry an estimated/actual pair (time is derived).
ACTUAL_RESOURCE_KEYS = ("energy", "money")

# The most periods one request may cover, so a long window can't build a huge response.
# That is about 2¾ years of days; the UI asks for at most about 14 months.
MAX_PERIODS = 1000


class PeriodRangeError(Exception):
    """Raised for a window that covers too many periods or dates outside the supported range."""


def bucket_key(dt: datetime, granularity: Granularity, tz: str = DEFAULT_ZONE) -> str:
    """Return the period key for an instant, using its local date in the user's zone `tz`."""
    local = dt.astimezone(zone_info(tz))
    if granularity == "day":
        return local.strftime("%Y-%m-%d")
    if granularity == "week":
        # ISO week, anchored to that week's local Monday for a sortable, unambiguous key.
        monday = local.date() - timedelta(days=local.weekday())
        return monday.strftime("%Y-%m-%d")
    if granularity == "month":
        return local.strftime("%Y-%m")
    if granularity == "year":
        return local.strftime("%Y")
    raise ValueError(f"Unknown granularity: {granularity}")


def local_midnight(day: date, tz: str) -> datetime:
    """Return the UTC instant at which `day` starts in zone `tz`."""
    # fold=0: if midnight falls in a DST gap, this is the first instant of the day.
    return datetime.combine(day, time(), tzinfo=zone_info(tz)).astimezone(UTC)


def period_start(dt: datetime, granularity: Granularity, tz: str = DEFAULT_ZONE) -> datetime:
    """Return the UTC start of the local period in zone `tz` that contains the instant `dt`."""
    day = as_utc(dt).astimezone(zone_info(tz)).date()
    if granularity == "week":
        day -= timedelta(days=day.weekday())
    elif granularity == "month":
        day = day.replace(day=1)
    elif granularity == "year":
        day = day.replace(month=1, day=1)
    elif granularity != "day":
        raise ValueError(f"Unknown granularity: {granularity}")
    return local_midnight(day, tz)


def shift_period(
    start: datetime, granularity: Granularity, steps: int, tz: str = DEFAULT_ZONE
) -> datetime:
    """Shift a local period start by whole periods, by calendar date so DST can't skew it."""
    day = start.astimezone(zone_info(tz)).date()
    if granularity == "day":
        day += timedelta(days=steps)
    elif granularity == "week":
        day += timedelta(weeks=steps)
    elif granularity == "month":
        year, month_index = divmod(day.year * 12 + day.month - 1 + steps, 12)
        day = date(year, month_index + 1, 1)
    elif granularity == "year":
        day = date(day.year + steps, 1, 1)
    else:
        raise ValueError(f"Unknown granularity: {granularity}")
    return local_midnight(day, tz)


def window_period_starts(
    start: datetime, end: datetime, granularity: Granularity, tz: str
) -> list[datetime]:
    """Return the UTC starts of the local periods that overlap the window [start, end).

    Raises PeriodRangeError past MAX_PERIODS or the dates Python can represent.
    """
    if granularity not in VALID_GRANULARITIES:
        raise ValueError(f"Unknown granularity: {granularity}")
    start, end = as_utc(start), as_utc(end)
    starts: list[datetime] = []
    if start >= end:
        return starts
    try:
        current = period_start(start, granularity, tz)
        while current < end:
            if len(starts) == MAX_PERIODS:
                raise PeriodRangeError(
                    f"The window covers more than {MAX_PERIODS} periods; "
                    "choose a shorter window or a longer period"
                )
            starts.append(current)
            current = shift_period(current, granularity, 1, tz)
    except (OverflowError, ValueError) as exc:
        raise PeriodRangeError("The window is outside the supported dates") from exc
    return starts


def _empty_totals() -> dict[str, Decimal]:
    return {"time": Decimal("0"), "energy": Decimal("0"), "money": Decimal("0")}


def _empty_actuals() -> dict[str, Decimal | None]:
    """Actuals start absent (None) and become numeric only once one is logged."""
    return {"energy": None, "money": None}


class _Accumulator:
    """Running estimated totals plus presence-aware actual totals for one bucket."""

    def __init__(self) -> None:
        self.count = 0
        self.totals = _empty_totals()
        self.actuals = _empty_actuals()
        self.variances = _empty_actuals()

    def add(self, occ: OccurrenceOut) -> None:
        self.count += 1
        self.totals["time"] += Decimal(str(occ.duration_hours))
        for cost in occ.costs:
            key = cost.resource_key
            if key not in ACTUAL_RESOURCE_KEYS:
                continue
            self.totals[key] += cost.estimated_amount
            if cost.actual_amount is not None:
                self.actuals[key] = cost.actual_amount + (self.actuals[key] or Decimal("0"))
                # Only an occurrence with an actual can miss its estimate.
                miss = cost.actual_amount - cost.estimated_amount
                self.variances[key] = miss + (self.variances[key] or Decimal("0"))

    def resource_totals(self) -> ResourceTotals:
        return ResourceTotals(**self.totals)

    def actual_totals(self) -> ActualTotals:
        return ActualTotals(**self.actuals)

    def variance(self) -> ResourceVariance:
        """Σ(actual − estimate) over occurrences that logged an actual; None where none did."""
        return ResourceVariance(**self.variances)


def aggregate(
    occurrences: list[OccurrenceOut],
    granularity: Granularity,
    group_by_tag: bool = False,
    tz: str = DEFAULT_ZONE,
    periods: list[str] | None = None,
) -> list[AggregateBucket]:
    """Group occurrences into period buckets with per-resource estimated/actual totals.

    Periods are local days, weeks (from Monday 00:00), months and years in the user's
    zone `tz`. Each bucket carries estimated totals, logged-actual totals (absent where
    no actual was logged), and the variance of the occurrences that logged an actual.
    When group_by_tag is set, each bucket also carries a per-tag breakdown; an occurrence
    with multiple tags contributes to each of its tags, and an untagged occurrence is
    grouped under '(untagged)'.

    By default only periods with occurrences are returned, sorted. With `periods` (keys
    in order), exactly those are returned, zero where nothing happened; occurrences in
    other periods are left out.
    """
    if granularity not in VALID_GRANULARITIES:
        raise ValueError(f"Unknown granularity: {granularity}")

    buckets: dict[str, _Accumulator] = defaultdict(_Accumulator)
    tag_buckets: dict[str, dict[str, _Accumulator]] = defaultdict(lambda: defaultdict(_Accumulator))

    for occ in occurrences:
        key = bucket_key(occ.start_at, granularity, tz)
        buckets[key].add(occ)
        if group_by_tag:
            labels = [t.name for t in occ.tags] or ["(untagged)"]
            for label in labels:
                tag_buckets[key][label].add(occ)

    result: list[AggregateBucket] = []
    for key in sorted(buckets) if periods is None else periods:
        acc = buckets[key]  # an empty accumulator for a period without occurrences
        breakdown = None
        if group_by_tag:
            breakdown = [
                TagBreakdown(
                    tag=label,
                    totals=tag_buckets[key][label].resource_totals(),
                    actual=tag_buckets[key][label].actual_totals(),
                    variance=tag_buckets[key][label].variance(),
                )
                for label in sorted(tag_buckets[key])
            ]
        result.append(
            AggregateBucket(
                period=key,
                totals=acc.resource_totals(),
                actual=acc.actual_totals(),
                variance=acc.variance(),
                occurrence_count=acc.count,
                by_tag=breakdown,
            )
        )
    return result


def apply_rolling(buckets: list[AggregateBucket], window: int) -> list[AggregateBucket]:
    """Set each bucket's `rolling` to the sum of the trailing `window` buckets.

    Operates over bucket counts (trailing N buckets at the chosen granularity), so the
    computation is granularity-agnostic. Sign is preserved (energy stays signed). Buckets
    are assumed sorted by period, as returned by `aggregate`.
    """
    if window < 1:
        raise ValueError("rolling window must be >= 1")
    for i, bucket in enumerate(buckets):
        window_slice = buckets[max(0, i - window + 1) : i + 1]
        rolled = _empty_totals()
        for b in window_slice:
            rolled["time"] += b.totals.time
            rolled["energy"] += b.totals.energy
            rolled["money"] += b.totals.money
        bucket.rolling = ResourceTotals(**rolled)
    return buckets


def build_aggregates(
    db: Session,
    user_id: uuid.UUID,
    start: datetime,
    end: datetime,
    granularity: Granularity,
    *,
    tz: str,
    group_by_tag: bool = False,
    rolling_window: int | None = None,
) -> list[AggregateBucket]:
    """Total the user's load for every local period that overlaps the window [start, end).

    Periods without events come back as zeros, so the periods are consecutive. A period
    cut by `start` or `end` counts only the part inside the window. Raises
    PeriodRangeError for a window that is too long or out of range.
    """
    start, end = as_utc(start), as_utc(end)
    starts = window_period_starts(start, end, granularity, tz)
    if not starts:
        return []
    occurrences = expand_event_occurrences(db, list_events(db, user_id), start, end)
    # Expansion includes `end`; the window doesn't, so an event exactly at `end` belongs
    # to the next window and not to an extra period after this one.
    in_window = [occ for occ in occurrences if occ.start_at < end]
    buckets = aggregate(
        in_window,
        granularity,
        group_by_tag=group_by_tag,
        tz=tz,
        periods=[bucket_key(s, granularity, tz) for s in starts],
    )
    if rolling_window is not None:
        apply_rolling(buckets, rolling_window)
    return buckets
