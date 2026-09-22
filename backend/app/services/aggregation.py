"""Aggregate event occurrences into per-period resource totals."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.schemas.aggregate import AggregateBucket, ResourceTotals, TagBreakdown
from app.schemas.event import OccurrenceOut

Granularity = str  # one of: day, week, month, year
VALID_GRANULARITIES = ("day", "week", "month", "year")


def bucket_key(dt: datetime, granularity: Granularity) -> str:
    """Return the canonical bucket label for a datetime at the given granularity."""
    dt = dt.astimezone(UTC)
    if granularity == "day":
        return dt.strftime("%Y-%m-%d")
    if granularity == "week":
        # ISO week, anchored to that week's Monday for a sortable, unambiguous key.
        monday = (dt - timedelta(days=dt.weekday())).date()
        return monday.strftime("%Y-%m-%d")
    if granularity == "month":
        return dt.strftime("%Y-%m")
    if granularity == "year":
        return dt.strftime("%Y")
    raise ValueError(f"Unknown granularity: {granularity}")


def _empty_totals() -> dict[str, Decimal]:
    return {"time": Decimal("0"), "energy": Decimal("0"), "money": Decimal("0")}


def _add_occurrence(totals: dict[str, Decimal], occ: OccurrenceOut) -> None:
    """Add a single occurrence's resources into a running totals dict."""
    totals["time"] += Decimal(str(occ.duration_hours))
    for cost in occ.costs:
        if cost.resource_key in ("energy", "money"):
            totals[cost.resource_key] += cost.estimated_amount


def aggregate(
    occurrences: list[OccurrenceOut],
    granularity: Granularity,
    group_by_tag: bool = False,
) -> list[AggregateBucket]:
    """Group occurrences into period buckets with per-resource totals.

    When group_by_tag is set, each bucket also carries a per-tag breakdown.
    An occurrence with multiple tags contributes to each of its tags; an
    untagged occurrence is grouped under the '(untagged)' label.
    """
    if granularity not in VALID_GRANULARITIES:
        raise ValueError(f"Unknown granularity: {granularity}")

    buckets: dict[str, dict[str, Decimal]] = defaultdict(_empty_totals)
    tag_buckets: dict[str, dict[str, dict[str, Decimal]]] = defaultdict(
        lambda: defaultdict(_empty_totals)
    )

    for occ in occurrences:
        key = bucket_key(occ.start_at, granularity)
        _add_occurrence(buckets[key], occ)
        if group_by_tag:
            labels = [t.name for t in occ.tags] or ["(untagged)"]
            for label in labels:
                _add_occurrence(tag_buckets[key][label], occ)

    result: list[AggregateBucket] = []
    for key in sorted(buckets):
        breakdown = None
        if group_by_tag:
            breakdown = [
                TagBreakdown(tag=label, totals=ResourceTotals(**tag_buckets[key][label]))
                for label in sorted(tag_buckets[key])
            ]
        result.append(
            AggregateBucket(
                period=key,
                totals=ResourceTotals(**buckets[key]),
                by_tag=breakdown,
            )
        )
    return result
