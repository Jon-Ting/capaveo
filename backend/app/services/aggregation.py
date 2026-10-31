"""Aggregate event occurrences into per-period resource totals."""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from app.schemas.aggregate import (
    ActualTotals,
    AggregateBucket,
    ResourceTotals,
    ResourceVariance,
    TagBreakdown,
)
from app.schemas.event import OccurrenceOut
from app.services.recurrence import as_utc
from app.services.timezones import DEFAULT_ZONE, zone_info

Granularity = str  # one of: day, week, month, year
VALID_GRANULARITIES = ("day", "week", "month", "year")

# User-entered resources that carry an estimated/actual pair (time is derived).
ACTUAL_RESOURCE_KEYS = ("energy", "money")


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


def _empty_totals() -> dict[str, Decimal]:
    return {"time": Decimal("0"), "energy": Decimal("0"), "money": Decimal("0")}


def _empty_actuals() -> dict[str, Decimal | None]:
    """Actuals start absent (None) and become numeric only once one is logged."""
    return {"energy": None, "money": None}


class _Accumulator:
    """Running estimated totals plus presence-aware actual totals for one bucket."""

    def __init__(self) -> None:
        self.totals = _empty_totals()
        self.actuals = _empty_actuals()
        self.variances = _empty_actuals()

    def add(self, occ: OccurrenceOut) -> None:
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
) -> list[AggregateBucket]:
    """Group occurrences into period buckets with per-resource estimated/actual totals.

    Periods are local days, weeks (from Monday 00:00), months and years in the user's
    zone `tz`. Each bucket carries estimated totals, logged-actual totals (absent where
    no actual was logged), and the variance of the occurrences that logged an actual.
    When group_by_tag is set, each bucket also carries a per-tag breakdown; an occurrence
    with multiple tags contributes to each of its tags, and an untagged occurrence is
    grouped under '(untagged)'.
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
    for key in sorted(buckets):
        acc = buckets[key]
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
