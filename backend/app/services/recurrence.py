"""RRULE expansion and EXDATE handling (RFC 5545 via python-dateutil)."""

import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from dateutil.rrule import rrule as RecurrenceRule
from dateutil.rrule import rruleset, rrulestr

from app.services.timezones import DEFAULT_ZONE, zone_info

logger = logging.getLogger(__name__)

# How far a zone's DST or offset change can move an occurrence (at most 2 h, plus margin).
_MAX_REANCHOR_SHIFT = timedelta(hours=3)


class RecurrenceError(Exception):
    """Raised for an invalid RRULE string (mapped to HTTP 400)."""


def validate_rrule(rrule: str, dtstart: datetime) -> None:
    """Parse the rule to confirm it is well-formed; raise RecurrenceError if not."""
    try:
        rrulestr(rrule, dtstart=dtstart)
    except (ValueError, TypeError) as exc:
        raise RecurrenceError(f"Invalid recurrence rule: {exc}") from exc


def parse_exdates(exdates: str | None) -> set[datetime]:
    """Parse a comma-separated ISO datetime list into a set of aware datetimes."""
    if not exdates:
        return set()
    result: set[datetime] = set()
    for raw in exdates.split(","):
        raw = raw.strip()
        if raw:
            result.add(as_utc(datetime.fromisoformat(raw)))
    return result


def serialize_exdates(dates: set[datetime]) -> str | None:
    """Serialize a set of datetimes back to a comma-separated ISO string."""
    if not dates:
        return None
    return ",".join(sorted(d.isoformat() for d in dates))


def as_utc(dt: datetime) -> datetime:
    """Normalize to timezone-aware UTC for consistent comparison."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def parse_ical_dt(value: str, tz: str = DEFAULT_ZONE) -> datetime:
    """Parse an RFC 5545 date/date-time value into a UTC instant.

    Handles `YYYYMMDDTHHMMSSZ` (UTC), floating `YYYYMMDDTHHMMSS` (read in `tz`) and
    date-only `YYYYMMDD` (local midnight in `tz`). An unknown `tz` falls back to UTC.
    """
    value = value.strip()
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    if "T" in value:
        naive = datetime.strptime(value, "%Y%m%dT%H%M%S")
        return naive.replace(tzinfo=zone_info(tz)).astimezone(UTC)
    naive = datetime.strptime(value, "%Y%m%d")
    return naive.replace(tzinfo=zone_info(tz)).astimezone(UTC)


def format_ical_utc(dt: datetime) -> str:
    """Render a UTC instant as an RFC 5545 basic UTC date-time (`YYYYMMDDTHHMMSSZ`)."""
    return as_utc(dt).strftime("%Y%m%dT%H%M%SZ")


def _local_rule(rrule: str, dtstart: datetime, tz: str) -> RecurrenceRule | rruleset:
    """Build the rule with `dtstart` in zone `tz`, so it repeats at the same local time."""
    return rrulestr(rrule, dtstart=as_utc(dtstart).astimezone(zone_info(tz)))


def expand_occurrences(
    *,
    dtstart: datetime,
    rrule: str | None,
    exdates: str | None,
    window_start: datetime,
    window_end: datetime,
    tz: str = DEFAULT_ZONE,
) -> list[datetime]:
    """Return occurrence starts (UTC) within [window_start, window_end].

    Non-recurring events yield at most their single start. Recurring events are
    expanded in their own zone `tz`, so a 09:00 series stays at 09:00 local time
    across DST changes, minus any cancelled (EXDATE) occurrences.
    """
    win_start = as_utc(window_start)
    win_end = as_utc(window_end)
    start = as_utc(dtstart)

    if rrule is None:
        return [start] if win_start <= start <= win_end else []

    cancelled = parse_exdates(exdates)
    rule = _local_rule(rrule, start, tz)
    # between() is inclusive on both ends.
    occurrences = (as_utc(occ) for occ in rule.between(win_start, win_end, inc=True))
    return [occ for occ in occurrences if occ not in cancelled]


def reanchor_instants(
    *, dtstart: datetime, rrule: str, instants: Iterable[datetime], tz: str
) -> dict[datetime, datetime] | None:
    """Map each instant (UTC) to the nearest occurrence of the series expanded in `tz`.

    An instant with no occurrence within 3 h maps to itself. Returns None if the rule
    can't be parsed.
    """
    try:
        rule = _local_rule(rrule, dtstart, tz)
    except (ValueError, TypeError):
        return None
    moved: dict[datetime, datetime] = {}
    for instant in map(as_utc, instants):
        nearby = rule.between(
            instant - _MAX_REANCHOR_SHIFT, instant + _MAX_REANCHOR_SHIFT, inc=True
        )
        nearest = min(nearby, key=lambda occ: abs(occ - instant), default=None)
        # No occurrence nearby: the instant no longer belongs to the series; keep it as is.
        moved[instant] = instant if nearest is None else as_utc(nearest)
    return moved


def reanchor_exdates(*, dtstart: datetime, rrule: str, exdates: str | None, tz: str) -> str | None:
    """Move each cancelled instant onto the nearest occurrence of the series expanded in `tz`."""
    cancelled = parse_exdates(exdates)
    if not cancelled:
        return exdates
    moved = reanchor_instants(dtstart=dtstart, rrule=rrule, instants=cancelled, tz=tz)
    if moved is None:
        logger.warning("Kept cancelled dates of an unparseable rule unchanged")
        return exdates
    return serialize_exdates(set(moved.values()))


def shift_instants(
    *,
    old_start: datetime,
    new_start: datetime,
    new_rrule: str,
    instants: Iterable[datetime],
    tz: str,
) -> dict[datetime, datetime] | None:
    """Shift each instant by the series-start delta and snap it onto the new series.

    Used when a series' start moves but its rule is unchanged: every occurrence moves by the
    same wall-clock step, so each cancelled date/actual follows its occurrence. Each instant is
    shifted by ``new_start - old_start`` then snapped to the nearest occurrence of the new
    series within 3 h (which absorbs any DST wobble). Returns None if any shifted instant lands
    with no occurrence nearby (the shift isn't clean) or the rule can't be parsed.
    """
    try:
        rule = _local_rule(new_rrule, new_start, tz)
    except (ValueError, TypeError):
        return None
    delta = as_utc(new_start) - as_utc(old_start)
    result: dict[datetime, datetime] = {}
    for instant in map(as_utc, instants):
        shifted = instant + delta
        nearby = rule.between(
            shifted - _MAX_REANCHOR_SHIFT, shifted + _MAX_REANCHOR_SHIFT, inc=True
        )
        nearest = min(nearby, key=lambda occ: abs(occ - shifted), default=None)
        if nearest is None:
            # The shifted date fell off the new series: this edit can't shift it cleanly.
            return None
        result[instant] = as_utc(nearest)
    return result


def last_started_occurrence(
    *, dtstart: datetime, rrule: str, exdates: str | None, tz: str, as_of: datetime
) -> datetime | None:
    """Return the series' last live occurrence starting by `as_of`, else its first live one.

    None if the rule can't be parsed or every occurrence is cancelled.
    """
    cancelled = parse_exdates(exdates)
    try:
        rule = _local_rule(rrule, dtstart, tz)
    except (ValueError, TypeError):
        return None
    as_of = as_utc(as_of)
    latest: datetime | None = None
    for occurrence in map(as_utc, rule):
        if occurrence in cancelled:
            continue
        if occurrence > as_of:
            return latest or occurrence
        latest = occurrence
    return latest
