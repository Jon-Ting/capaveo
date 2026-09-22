"""Unit tests for the aggregation service bucketing and summing."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.schemas.event import CostOut, OccurrenceOut, TagRef
from app.services.aggregation import aggregate, bucket_key


def _occ(start, hours, energy=0, money=0, tags=()):
    costs = [
        CostOut(resource_key="energy", estimated_amount=Decimal(str(energy))),
        CostOut(resource_key="money", estimated_amount=Decimal(str(money))),
    ]
    tag_refs = [
        TagRef(id=__import__("uuid").uuid4(), name=n, color="#888888", kind="general") for n in tags
    ]
    return OccurrenceOut(
        event_id=__import__("uuid").uuid4(),
        title="x",
        start_at=start,
        end_at=start,
        duration_hours=hours,
        is_recurring=False,
        costs=costs,
        tags=tag_refs,
    )


def _dt(y, m, d, h=9):
    return datetime(y, m, d, h, tzinfo=UTC)


def test_bucket_key_day() -> None:
    assert bucket_key(_dt(2026, 1, 5), "day") == "2026-01-05"


def test_bucket_key_week_anchors_to_monday() -> None:
    # 2026-01-08 is a Thursday; its ISO week Monday is 2026-01-05.
    assert bucket_key(_dt(2026, 1, 8), "week") == "2026-01-05"


def test_bucket_key_month_year() -> None:
    assert bucket_key(_dt(2026, 3, 15), "month") == "2026-03"
    assert bucket_key(_dt(2026, 3, 15), "year") == "2026"


def test_bad_granularity_raises() -> None:
    with pytest.raises(ValueError):
        aggregate([], "fortnight")


def test_daily_totals() -> None:
    occ = [
        _occ(_dt(2026, 1, 5), 2.0, energy=3, money=50),
        _occ(_dt(2026, 1, 5), 1.0, energy=1, money=10),
        _occ(_dt(2026, 1, 6), 0.5, energy=-2, money=0),
    ]
    result = aggregate(occ, "day")
    assert len(result) == 2
    d5 = result[0]
    assert d5.period == "2026-01-05"
    assert d5.totals.time == Decimal("3.0")
    assert d5.totals.energy == Decimal("4")
    assert d5.totals.money == Decimal("60")
    assert result[1].totals.energy == Decimal("-2")


def test_weekly_grouping_collapses_days() -> None:
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy=1),  # Mon
        _occ(_dt(2026, 1, 8), 2.0, energy=2),  # Thu, same ISO week
    ]
    result = aggregate(occ, "week")
    assert len(result) == 1
    assert result[0].period == "2026-01-05"
    assert result[0].totals.time == Decimal("3.0")


def test_group_by_tag_breakdown() -> None:
    occ = [
        _occ(_dt(2026, 1, 5), 2.0, energy=5, tags=("Family",)),
        _occ(_dt(2026, 1, 6), 1.0, energy=3, tags=("Work",)),
        _occ(_dt(2026, 1, 7), 1.0, energy=1),  # untagged
    ]
    result = aggregate(occ, "week", group_by_tag=True)
    assert len(result) == 1
    bd = {b.tag: b.totals for b in result[0].by_tag}
    assert set(bd) == {"Family", "Work", "(untagged)"}
    assert bd["Family"].energy == Decimal("5")
    assert bd["Work"].energy == Decimal("3")
    assert bd["(untagged)"].energy == Decimal("1")


def test_multi_tag_occurrence_counts_in_each_tag() -> None:
    occ = [_occ(_dt(2026, 1, 5), 2.0, energy=4, tags=("Family", "Work"))]
    result = aggregate(occ, "week", group_by_tag=True)
    bd = {b.tag: b.totals for b in result[0].by_tag}
    # The occurrence contributes to both tags (breakdown can exceed bucket total).
    assert bd["Family"].energy == Decimal("4")
    assert bd["Work"].energy == Decimal("4")
    # Bucket total counts it once.
    assert result[0].totals.energy == Decimal("4")


def test_no_breakdown_without_group_by() -> None:
    result = aggregate([_occ(_dt(2026, 1, 5), 1.0)], "day")
    assert result[0].by_tag is None
