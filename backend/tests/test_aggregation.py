"""Unit tests for the aggregation service bucketing and summing."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.schemas.event import CostOut, OccurrenceOut, TagRef
from app.services.aggregation import (
    aggregate,
    bucket_key,
    period_start,
    shift_period,
    time_by_period,
)


def _occ(start, hours, energy=0, money=0, tags=(), all_day=False):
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
        end_at=start + timedelta(hours=hours),
        all_day=all_day,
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


SYD = "Australia/Sydney"
CHI = "America/Chicago"


@pytest.mark.parametrize(
    ("tz", "local", "day", "week", "month", "year"),
    [
        # Sydney DST starts Sun 4 Oct 2026: before, after, and late on the change day.
        (SYD, datetime(2026, 10, 4, 0, 30), "2026-10-04", "2026-09-28", "2026-10", "2026"),
        (SYD, datetime(2026, 10, 4, 9, 0), "2026-10-04", "2026-09-28", "2026-10", "2026"),
        (SYD, datetime(2026, 10, 4, 23, 30), "2026-10-04", "2026-09-28", "2026-10", "2026"),
        # Monday 00:30 local is still Sunday in UTC; it starts the new local week.
        (SYD, datetime(2026, 10, 5, 0, 30), "2026-10-05", "2026-10-05", "2026-10", "2026"),
        (SYD, datetime(2026, 11, 9, 9, 0), "2026-11-09", "2026-11-09", "2026-11", "2026"),
        (SYD, datetime(2027, 1, 1, 0, 30), "2027-01-01", "2026-12-28", "2027-01", "2027"),
        # Sydney DST ends Sun 4 Apr 2027.
        (SYD, datetime(2027, 4, 4, 0, 30), "2027-04-04", "2027-03-29", "2027-04", "2027"),
        (SYD, datetime(2027, 4, 4, 9, 0), "2027-04-04", "2027-03-29", "2027-04", "2027"),
        (SYD, datetime(2027, 4, 4, 23, 30), "2027-04-04", "2027-03-29", "2027-04", "2027"),
        # Chicago: 23:30 on Sat 31 Oct is already 1 Nov in UTC.
        (CHI, datetime(2026, 10, 31, 23, 30), "2026-10-31", "2026-10-26", "2026-10", "2026"),
        # Chicago DST ends Sun 1 Nov 2026.
        (CHI, datetime(2026, 11, 1, 0, 30), "2026-11-01", "2026-10-26", "2026-11", "2026"),
        (CHI, datetime(2026, 11, 1, 9, 0), "2026-11-01", "2026-10-26", "2026-11", "2026"),
        (CHI, datetime(2026, 11, 1, 23, 30), "2026-11-01", "2026-10-26", "2026-11", "2026"),
        (CHI, datetime(2026, 12, 31, 23, 30), "2026-12-31", "2026-12-28", "2026-12", "2026"),
        # Chicago DST starts Sun 14 Mar 2027.
        (CHI, datetime(2027, 3, 14, 0, 30), "2027-03-14", "2027-03-08", "2027-03", "2027"),
        (CHI, datetime(2027, 3, 14, 9, 0), "2027-03-14", "2027-03-08", "2027-03", "2027"),
        (CHI, datetime(2027, 3, 14, 23, 30), "2027-03-14", "2027-03-08", "2027-03", "2027"),
    ],
)
def test_bucket_keys_use_the_local_date(
    tz: str, local: datetime, day: str, week: str, month: str, year: str
) -> None:
    """Every period key follows the local calendar, whatever the UTC date is."""
    instant = local.replace(tzinfo=ZoneInfo(tz)).astimezone(UTC)
    keys = [bucket_key(instant, g, tz) for g in ("day", "week", "month", "year")]
    assert keys == [day, week, month, year]


@pytest.mark.parametrize(
    ("granularity", "first_day"),
    [
        ("day", datetime(2027, 4, 4)),
        ("week", datetime(2027, 3, 29)),
        ("month", datetime(2027, 4, 1)),
        ("year", datetime(2027, 1, 1)),
    ],
)
def test_period_start_is_local_midnight_of_the_first_day(
    granularity: str, first_day: datetime
) -> None:
    """09:00 on Sun 4 Apr 2027 in Sydney (DST ends that day) is still Saturday in UTC."""
    instant = datetime(2027, 4, 4, 9, tzinfo=ZoneInfo(SYD)).astimezone(UTC)
    assert period_start(instant, granularity, SYD) == first_day.replace(tzinfo=ZoneInfo(SYD))


def test_shift_period_steps_by_local_calendar_periods() -> None:
    """A shifted start stays on local midnight, so the week DST starts is 167 hours long."""
    week = period_start(datetime(2026, 9, 30, tzinfo=UTC), "week", SYD)  # Mon 28 Sep
    next_week = shift_period(week, "week", 1, SYD)
    assert next_week - week == timedelta(hours=167)  # Sydney DST starts Sun 4 Oct 2026
    assert shift_period(next_week, "week", -1, SYD) == week

    year = period_start(datetime(2026, 6, 1, tzinfo=UTC), "year", SYD)
    assert shift_period(year, "year", 1, SYD) == datetime(2027, 1, 1, tzinfo=ZoneInfo(SYD))
    assert shift_period(year, "year", -2, SYD) == datetime(2024, 1, 1, tzinfo=ZoneInfo(SYD))


def test_aggregate_groups_by_local_week() -> None:
    """Monday 09:00 in Sydney is Sunday 22:00 UTC; it belongs to the Monday's week."""
    monday_morning = datetime(2026, 11, 9, 9, tzinfo=ZoneInfo(SYD))
    sunday_night = datetime(2026, 11, 15, 23, 30, tzinfo=ZoneInfo(SYD))
    result = aggregate(
        [_occ(monday_morning, 1.0, energy=2), _occ(sunday_night, 1.0, energy=3)], "week", tz=SYD
    )
    # Energy stays on each event's start week; the Sunday 23:30 event's time spills 0.5 h
    # into the next week (D5 split), but its energy does not.
    by_week = {(b.period, b.totals.energy) for b in result}
    assert ("2026-11-09", Decimal("5")) in by_week
    assert ("2026-11-16", Decimal("0")) in by_week


def test_aggregate_with_periods_returns_exactly_those_periods() -> None:
    """Asked-for periods come back in order, empty ones as zeros; others are left out."""
    occ = [_occ(_dt(2026, 1, 6), 1.0, energy=2), _occ(_dt(2026, 1, 20), 1.0, energy=5)]
    result = aggregate(occ, "week", periods=["2026-01-05", "2026-01-12"])
    assert [(b.period, b.totals.energy, b.occurrence_count) for b in result] == [
        ("2026-01-05", Decimal("2"), 1),
        ("2026-01-12", Decimal("0"), 0),
    ]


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


# --- D5: all-day and multi-day time rules ----------------------------------


def test_all_day_event_counts_zero_time_but_keeps_costs() -> None:
    """An all-day event adds 0 h of time; its energy/money still count on the day."""
    occ = _occ(_dt(2026, 1, 5, 0), 24.0, energy=3, money=50, all_day=True)
    result = aggregate([occ], "day")
    assert len(result) == 1
    assert result[0].period == "2026-01-05"
    assert result[0].totals.time == Decimal("0")
    assert result[0].totals.energy == Decimal("3")
    assert result[0].totals.money == Decimal("50")
    assert result[0].occurrence_count == 1


def test_time_by_period_all_day_is_empty() -> None:
    assert time_by_period(_occ(_dt(2026, 1, 5, 0), 24.0, all_day=True), "day", "UTC") == {}


def test_overnight_event_splits_time_across_two_days() -> None:
    """A 22:00–02:00 event charges 2 h to its start day and 2 h to the next."""
    occ = _occ(datetime(2026, 1, 5, 22, tzinfo=UTC), 4.0, energy=5)
    result = aggregate([occ], "day")
    by_period = {b.period: b.totals.time for b in result}
    assert by_period == {"2026-01-05": Decimal("2"), "2026-01-06": Decimal("2")}
    # Energy and the occurrence count stay on the start day only.
    start_day = next(b for b in result if b.period == "2026-01-05")
    spill_day = next(b for b in result if b.period == "2026-01-06")
    assert start_day.totals.energy == Decimal("5")
    assert start_day.occurrence_count == 1
    assert spill_day.totals.energy == Decimal("0")
    assert spill_day.occurrence_count == 0


def test_overnight_split_uses_local_midnight_in_the_users_zone() -> None:
    """Split boundaries are the user's local midnights, not UTC midnight."""
    # 23:00–01:00 Sydney on 5–6 Jan 2026 (AEDT, +11): 13:00 UTC to 14:00 UTC next day.
    start = datetime(2026, 1, 5, 23, tzinfo=ZoneInfo(SYD))
    occ = _occ(start.astimezone(UTC), 2.0)
    result = aggregate([occ], "day", tz=SYD)
    by_period = {b.period: b.totals.time for b in result}
    assert by_period == {"2026-01-05": Decimal("1"), "2026-01-06": Decimal("1")}


def test_multi_day_timed_event_splits_across_every_day_it_covers() -> None:
    """A 48 h timed event starting at midnight covers three local days."""
    occ = _occ(_dt(2026, 1, 5, 0), 48.0)
    result = aggregate([occ], "day")
    by_period = {b.period: b.totals.time for b in result}
    assert by_period == {
        "2026-01-05": Decimal("24"),
        "2026-01-06": Decimal("24"),
    }
    # The split always sums back to the full duration.
    assert sum(by_period.values()) == Decimal("48")


def test_overnight_split_respects_group_by_tag() -> None:
    """A tagged overnight event's split time appears under its tag on each day."""
    occ = _occ(datetime(2026, 1, 5, 22, tzinfo=UTC), 4.0, tags=("Work",))
    result = aggregate([occ], "day", group_by_tag=True)
    time_by_tag = {b.period: {t.tag: t.totals.time for t in b.by_tag} for b in result}
    assert time_by_tag["2026-01-05"]["Work"] == Decimal("2")
    assert time_by_tag["2026-01-06"]["Work"] == Decimal("2")


# --- 5.3: draining / restorative energy split -----------------------------


def test_energy_split_into_draining_and_restorative() -> None:
    """Positive energy sums into draining, negative into restorative; both sum to net."""
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy=3),  # draining
        _occ(_dt(2026, 1, 5), 1.0, energy=2),  # draining
        _occ(_dt(2026, 1, 5), 1.0, energy=-4),  # restorative
    ]
    totals = aggregate(occ, "day")[0].totals
    assert totals.energy == Decimal("1")
    assert totals.energy_draining == Decimal("5")
    assert totals.energy_restorative == Decimal("-4")
    assert totals.energy_draining + totals.energy_restorative == totals.energy


def test_energy_split_all_restorative() -> None:
    """A day of only restorative events has zero draining and a negative net."""
    totals = aggregate([_occ(_dt(2026, 1, 5), 1.0, energy=-2)], "day")[0].totals
    assert totals.energy == Decimal("-2")
    assert totals.energy_draining == Decimal("0")
    assert totals.energy_restorative == Decimal("-2")


def test_energy_split_follows_per_tag_breakdown() -> None:
    """Each tag carries its own draining/restorative split."""
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy=4, tags=("Work",)),
        _occ(_dt(2026, 1, 6), 1.0, energy=-3, tags=("Rest",)),
    ]
    by_tag = {b.tag: b.totals for b in aggregate(occ, "week", group_by_tag=True)[0].by_tag}
    assert by_tag["Work"].energy_draining == Decimal("4")
    assert by_tag["Work"].energy_restorative == Decimal("0")
    assert by_tag["Rest"].energy_draining == Decimal("0")
    assert by_tag["Rest"].energy_restorative == Decimal("-3")
