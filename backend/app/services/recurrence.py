"""RRULE expansion and EXDATE handling (RFC 5545 via python-dateutil)."""

from datetime import UTC, datetime

from dateutil.rrule import rrulestr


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
            result.add(_as_utc(datetime.fromisoformat(raw)))
    return result


def serialize_exdates(dates: set[datetime]) -> str | None:
    """Serialize a set of datetimes back to a comma-separated ISO string."""
    if not dates:
        return None
    return ",".join(sorted(d.isoformat() for d in dates))


def _as_utc(dt: datetime) -> datetime:
    """Normalize to timezone-aware UTC for consistent comparison."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def expand_occurrences(
    *,
    dtstart: datetime,
    rrule: str | None,
    exdates: str | None,
    window_start: datetime,
    window_end: datetime,
) -> list[datetime]:
    """Return occurrence start datetimes within [window_start, window_end].

    Non-recurring events yield at most their single start. Recurring events are
    expanded from the rule, minus any cancelled (EXDATE) occurrences.
    """
    win_start = _as_utc(window_start)
    win_end = _as_utc(window_end)
    start = _as_utc(dtstart)

    if rrule is None:
        return [start] if win_start <= start <= win_end else []

    cancelled = parse_exdates(exdates)
    rule = rrulestr(rrule, dtstart=start)
    # between() is inclusive on both ends.
    occurrences = rule.between(win_start, win_end, inc=True)
    return [_as_utc(occ) for occ in occurrences if _as_utc(occ) not in cancelled]
