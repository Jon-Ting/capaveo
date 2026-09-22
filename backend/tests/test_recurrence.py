"""Unit tests for RRULE expansion and EXDATE handling."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.recurrence import (
    RecurrenceError,
    expand_occurrences,
    parse_exdates,
    serialize_exdates,
    validate_rrule,
)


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
