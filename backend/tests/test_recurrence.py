"""Unit tests for RRULE expansion and EXDATE handling."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.recurrence import (
    RecurrenceError,
    expand_occurrences,
    parse_exdates,
    reanchor_exdates,
    serialize_exdates,
    shift_instants,
    validate_rrule,
)

SYDNEY = ZoneInfo("Australia/Sydney")


def _dt(y, m, d, h=9) -> datetime:
    return datetime(y, m, d, h, tzinfo=UTC)


def test_non_recurring_in_window() -> None:
    occ = expand_occurrences(
        dtstart=_dt(2026, 1, 10),
        rrule=None,
        exdates=None,
        window_start=_dt(2026, 1, 1),
        window_end=_dt(2026, 1, 31),
    )
    assert occ == [_dt(2026, 1, 10)]


def test_non_recurring_outside_window() -> None:
    occ = expand_occurrences(
        dtstart=_dt(2026, 3, 10),
        rrule=None,
        exdates=None,
        window_start=_dt(2026, 1, 1),
        window_end=_dt(2026, 1, 31),
    )
    assert occ == []


def test_weekly_expansion() -> None:
    occ = expand_occurrences(
        dtstart=_dt(2026, 1, 5),  # Monday
        rrule="FREQ=WEEKLY;BYDAY=MO",
        exdates=None,
        window_start=_dt(2026, 1, 1),
        window_end=_dt(2026, 1, 31),
    )
    # Mondays in Jan 2026: 5, 12, 19, 26
    assert [d.day for d in occ] == [5, 12, 19, 26]


def test_monthly_expansion() -> None:
    occ = expand_occurrences(
        dtstart=_dt(2026, 1, 15),
        rrule="FREQ=MONTHLY",
        exdates=None,
        window_start=_dt(2026, 1, 1),
        window_end=_dt(2026, 6, 30),
    )
    assert [d.month for d in occ] == [1, 2, 3, 4, 5, 6]


def test_yearly_expansion() -> None:
    occ = expand_occurrences(
        dtstart=_dt(2024, 2, 2),
        rrule="FREQ=YEARLY",
        exdates=None,
        window_start=_dt(2024, 1, 1),
        window_end=_dt(2027, 1, 1),
    )
    assert [d.year for d in occ] == [2024, 2025, 2026]


def test_exdate_removes_one_occurrence() -> None:
    exdates = serialize_exdates({_dt(2026, 1, 12)})
    occ = expand_occurrences(
        dtstart=_dt(2026, 1, 5),
        rrule="FREQ=WEEKLY;BYDAY=MO",
        exdates=exdates,
        window_start=_dt(2026, 1, 1),
        window_end=_dt(2026, 1, 31),
    )
    assert [d.day for d in occ] == [5, 19, 26]  # 12 cancelled


def test_count_limited_rule() -> None:
    occ = expand_occurrences(
        dtstart=_dt(2026, 1, 5),
        rrule="FREQ=DAILY;COUNT=3",
        exdates=None,
        window_start=_dt(2026, 1, 1),
        window_end=_dt(2026, 12, 31),
    )
    assert [d.day for d in occ] == [5, 6, 7]


def test_dst_keeps_wall_clock_via_utc_dtstart() -> None:
    """A rule anchored in a DST zone should still expand without error."""
    tz = ZoneInfo("Australia/Sydney")
    start = datetime(2026, 3, 30, 9, tzinfo=tz)  # around AU autumn DST change
    occ = expand_occurrences(
        dtstart=start,
        rrule="FREQ=WEEKLY;COUNT=4",
        exdates=None,
        window_start=datetime(2026, 3, 1, tzinfo=tz),
        window_end=datetime(2026, 5, 1, tzinfo=tz),
    )
    assert len(occ) == 4
    # All returned datetimes are normalized to UTC.
    assert all(d.tzinfo == UTC for d in occ)


def test_validate_rrule_rejects_garbage() -> None:
    with pytest.raises(RecurrenceError):
        validate_rrule("NOT-A-RULE", _dt(2026, 1, 1))


def test_parse_exdates_roundtrip() -> None:
    dates = {_dt(2026, 1, 12), _dt(2026, 1, 19)}
    assert parse_exdates(serialize_exdates(dates)) == dates
    assert parse_exdates(None) == set()
    assert serialize_exdates(set()) is None


# --- expansion in the event's own zone ---


@pytest.mark.parametrize(
    ("tz", "first_monday", "window_end"),
    [
        # Sydney DST starts Sun 4 Oct 2026 and ends Sun 4 Apr 2027.
        ("Australia/Sydney", datetime(2026, 9, 28, 9), datetime(2027, 4, 30)),
        # Chicago DST ends Sun 1 Nov 2026 and starts Sun 14 Mar 2027.
        ("America/Chicago", datetime(2026, 10, 26, 9), datetime(2027, 3, 31)),
    ],
)
def test_weekly_series_keeps_its_local_time_across_both_dst_changes(
    tz: str, first_monday: datetime, window_end: datetime
) -> None:
    """A weekly 09:00 series stays at 09:00 local; only its UTC instant moves."""
    zone = ZoneInfo(tz)
    start = first_monday.replace(tzinfo=zone)
    occ = expand_occurrences(
        dtstart=start.astimezone(UTC),
        rrule="FREQ=WEEKLY",
        exdates=None,
        window_start=start,
        window_end=window_end.replace(tzinfo=zone),
        tz=tz,
    )
    local = [d.astimezone(zone) for d in occ]
    assert all(d.tzinfo == UTC for d in occ)
    assert all((d.weekday(), d.hour, d.minute) == (0, 9, 0) for d in local)
    # The window crosses both changes: the offset flips and comes back.
    assert len({d.utcoffset() for d in local}) == 2
    assert local[0].utcoffset() == local[-1].utcoffset()


def test_byday_rule_uses_the_local_weekday() -> None:
    """BYDAY=MO means Monday where the event is, not Monday in UTC (Sunday night there)."""
    start = datetime(2026, 9, 28, 9, tzinfo=SYDNEY)  # Mon 09:00 = Sun 23:00 UTC
    occ = expand_occurrences(
        dtstart=start,
        rrule="FREQ=WEEKLY;BYDAY=MO;COUNT=3",
        exdates=None,
        window_start=start,
        window_end=datetime(2026, 10, 31, tzinfo=SYDNEY),
        tz="Australia/Sydney",
    )
    assert [d.astimezone(SYDNEY).strftime("%a %d %H:%M") for d in occ] == [
        "Mon 28 09:00",
        "Mon 05 09:00",
        "Mon 12 09:00",
    ]


def test_exdate_cancels_a_local_occurrence_after_dst_starts() -> None:
    """A cancelled UTC instant matches the occurrence on the far side of a DST change."""
    start = datetime(2026, 9, 28, 9, tzinfo=SYDNEY)
    cancelled = datetime(2026, 10, 12, 9, tzinfo=SYDNEY).astimezone(UTC)
    occ = expand_occurrences(
        dtstart=start,
        rrule="FREQ=WEEKLY;COUNT=4",
        exdates=serialize_exdates({cancelled}),
        window_start=start,
        window_end=datetime(2026, 11, 1, tzinfo=SYDNEY),
        tz="Australia/Sydney",
    )
    assert [d.astimezone(SYDNEY).day for d in occ] == [28, 5, 19]


def test_reanchor_exdates_moves_cancelled_dates_with_the_series() -> None:
    """Cancelled dates from a UTC expansion land on the same occurrences in local time."""
    start = datetime(2026, 9, 28, 9, tzinfo=SYDNEY)  # 23:00 UTC while on AEST
    # Expanded in UTC, the 12 Oct occurrence was at 23:00 UTC (10:00 AEDT).
    old_oct_12 = datetime(2026, 10, 11, 23, tzinfo=UTC)
    not_in_series = datetime(2026, 10, 14, 3, tzinfo=UTC)  # a Wednesday
    moved = reanchor_exdates(
        dtstart=start,
        rrule="FREQ=WEEKLY",
        exdates=serialize_exdates({start.astimezone(UTC), old_oct_12, not_in_series}),
        tz="Australia/Sydney",
    )
    assert parse_exdates(moved) == {
        start.astimezone(UTC),  # same offset as the start: unchanged
        datetime(2026, 10, 11, 22, tzinfo=UTC),  # 09:00 AEDT
        not_in_series,  # nothing nearby: kept as it was
    }


def test_reanchor_exdates_without_cancelled_dates_is_a_no_op() -> None:
    assert (
        reanchor_exdates(dtstart=_dt(2026, 1, 5), rrule="FREQ=DAILY", exdates=None, tz="UTC")
        is None
    )


# --- shift_instants: a series' start moves, its cancelled dates/actuals follow ---


def test_shift_instants_moves_cancelled_dates_by_the_start_delta() -> None:
    """Moving a weekly series one day forward moves its cancelled occurrence one day too."""
    old_start = _dt(2026, 1, 5)  # Monday
    new_start = _dt(2026, 1, 6)  # Tuesday
    cancelled = _dt(2026, 1, 19)  # the 3rd occurrence (Mon)
    moved = shift_instants(
        old_start=old_start,
        new_start=new_start,
        new_rrule="FREQ=WEEKLY",
        instants=[cancelled],
        tz="UTC",
    )
    assert moved == {cancelled: _dt(2026, 1, 20)}  # now the 3rd Tuesday occurrence


def test_shift_instants_handles_a_dst_wobble_in_the_local_zone() -> None:
    """Across a Sydney DST change the UTC step wobbles; the snap absorbs it."""
    old_start = datetime(2026, 9, 28, 9, tzinfo=SYDNEY).astimezone(UTC)
    new_start = datetime(2026, 9, 29, 9, tzinfo=SYDNEY).astimezone(UTC)  # +1 day, same wall time
    # Cancel the 12 Oct (post-DST) Monday occurrence, as a UTC instant.
    cancelled = datetime(2026, 10, 12, 9, tzinfo=SYDNEY).astimezone(UTC)
    moved = shift_instants(
        old_start=old_start,
        new_start=new_start,
        new_rrule="FREQ=WEEKLY",
        instants=[cancelled],
        tz="Australia/Sydney",
    )
    # It lands on the 13 Oct 09:00 Sydney occurrence of the shifted series.
    expected = datetime(2026, 10, 13, 9, tzinfo=SYDNEY).astimezone(UTC)
    assert moved == {cancelled: expected}


def test_shift_instants_returns_none_when_a_date_falls_off_the_series() -> None:
    """A big start jump can leave a cancelled date with no nearby new occurrence."""
    moved = shift_instants(
        old_start=_dt(2026, 1, 5),
        new_start=_dt(2026, 6, 5),  # far away; weekly grid no longer aligns
        new_rrule="FREQ=WEEKLY",
        instants=[_dt(2026, 1, 19, 13)],  # an odd instant that won't snap
        tz="UTC",
    )
    assert moved is None


def test_shift_instants_returns_none_for_an_unparseable_rule() -> None:
    assert (
        shift_instants(
            old_start=_dt(2026, 1, 5),
            new_start=_dt(2026, 1, 6),
            new_rrule="NOT-A-RULE",
            instants=[_dt(2026, 1, 5)],
            tz="UTC",
        )
        is None
    )
