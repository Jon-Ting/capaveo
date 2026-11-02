"""Rolling load: the average of the last N consecutive periods, empty ones as zero."""

import random
import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import pytest

from app.schemas.event import CostOut, OccurrenceOut
from app.services.aggregation import aggregate, apply_rolling
from tests.conftest import register_and_login


def _occ(start, hours, energy=0):
    return OccurrenceOut(
        event_id=uuid.uuid4(),
        title="x",
        start_at=start,
        end_at=start,
        duration_hours=hours,
        is_recurring=False,
        costs=[CostOut(resource_key="energy", estimated_amount=Decimal(str(energy)))],
        tags=[],
    )


def _dt(y, m, d, h=9):
    return datetime(y, m, d, h, tzinfo=UTC)


def _days(*days: int) -> list[str]:
    """Day keys in January 2026."""
    return [f"2026-01-{d:02d}" for d in days]


def _decimals(*values: int | str) -> list[Decimal]:
    return [Decimal(v) for v in values]


def test_rolling_averages_the_last_n_periods() -> None:
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy=1),
        _occ(_dt(2026, 1, 6), 1.0, energy=2),
        _occ(_dt(2026, 1, 7), 1.0, energy=4),
    ]
    buckets = apply_rolling(aggregate(occ, "day", periods=_days(5, 6, 7)), window=2)
    # (this day + the day before) / 2; the day before 5 Jan counts as zero.
    assert [b.rolling.energy for b in buckets] == _decimals("0.5", "1.5", 3)
    assert [b.rolling.time for b in buckets] == _decimals("0.5", 1, 1)


def test_rolling_counts_empty_periods_as_zero() -> None:
    """The review saw sums over only the weeks with events; empty weeks count as zero."""
    weeks = ["2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26", "2026-02-02"]
    occ = [_occ(_dt(2026, 1, 5), 1.0, energy=6), _occ(_dt(2026, 1, 19), 1.0, energy=3)]
    buckets = apply_rolling(aggregate(occ, "week", periods=weeks), window=3)
    # Weekly energy 6, 0, 3, 0, 0 averaged over 3 weeks.
    assert [b.rolling.energy for b in buckets] == _decimals(2, 2, 3, 1, 1)


def test_rolling_window_longer_than_the_series_still_divides_by_the_window() -> None:
    occ = [_occ(_dt(2026, 1, 5), 1.0, energy=1), _occ(_dt(2026, 1, 6), 1.0, energy=2)]
    buckets = apply_rolling(aggregate(occ, "day", periods=_days(5, 6)), window=4)
    assert [b.rolling.energy for b in buckets] == _decimals("0.25", "0.75")


def test_rolling_preserves_energy_sign() -> None:
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy=-4),  # restorative
        _occ(_dt(2026, 1, 6), 1.0, energy=2),
    ]
    buckets = apply_rolling(aggregate(occ, "day", periods=_days(5, 6)), window=2)
    assert [b.rolling.energy for b in buckets] == _decimals(-2, -1)


def test_rolling_matches_its_definition_on_random_series() -> None:
    """The mean of the last N daily values, zero before the series, for many series."""
    rng = random.Random(15)
    for _ in range(200):
        values = [Decimal(rng.randint(-20, 20)) for _ in range(rng.randint(1, 30))]
        window = rng.randint(1, 10)
        days = [date(2026, 1, 1) + timedelta(days=i) for i in range(len(values))]
        # A zero day gets no event at all, so empty periods are covered too.
        occ = [
            _occ(datetime.combine(day, time(9), UTC), 1.0, energy=value)
            for day, value in zip(days, values, strict=True)
            if value
        ]
        buckets = apply_rolling(
            aggregate(occ, "day", periods=[day.isoformat() for day in days]), window
        )
        padded = [Decimal(0)] * (window - 1) + values
        expected = [sum(padded[i : i + window]) / window for i in range(len(values))]
        assert [b.rolling.energy for b in buckets] == expected


def test_rolling_window_must_be_positive() -> None:
    with pytest.raises(ValueError):
        apply_rolling(aggregate([_occ(_dt(2026, 1, 5), 1.0)], "day"), window=0)


def test_no_rolling_by_default() -> None:
    buckets = aggregate([_occ(_dt(2026, 1, 5), 1.0)], "day")
    assert buckets[0].rolling is None


# --- API tests ---

WINDOW = {"start": "2026-01-01T00:00:00+00:00", "end": "2026-02-01T00:00:00+00:00"}


def _mk_event(client, start, end, energy="0"):
    return client.post(
        "/events",
        json={
            "title": "e",
            "start_at": start,
            "end_at": end,
            "costs": [{"resource_key": "energy", "estimated_amount": energy}],
        },
    )


def _get(client, params) -> list[dict]:
    resp = client.get("/aggregates", params=params)
    assert resp.status_code == 200
    return resp.json()


def test_api_rolling_average_counts_every_day(auth_client) -> None:
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "2")
    _mk_event(auth_client, "2026-01-07T09:00:00+00:00", "2026-01-07T10:00:00+00:00", "4")
    buckets = _get(auth_client, {**WINDOW, "granularity": "day", "rolling_window": 2})
    rolling = {b["period"]: Decimal(b["rolling"]["energy"]) for b in buckets}
    assert len(rolling) == 31  # every day of January, with or without events
    # Daily energy 0, 2, 0, 4, 0, 0 from 4 Jan, averaged over 2 days.
    assert [rolling[d] for d in _days(4, 5, 6, 7, 8, 9)] == _decimals(0, 1, 1, 2, 2, 0)


def test_api_rolling_average_uses_the_weeks_before_the_window(sydney_client) -> None:
    """The first averages use real history rather than zeros; history isn't returned."""
    # Weekly energy for a Sydney user on the -5..+5 scale: 3 (week of 19 Oct), 3 (26 Oct),
    # 0 (2 Nov), 3 (9 Nov).
    for day, energy in [("2026-10-21", "3"), ("2026-10-27", "3"), ("2026-11-10", "3")]:
        _mk_event(sydney_client, f"{day}T09:00:00+11:00", f"{day}T10:00:00+11:00", energy)
    buckets = _get(
        sydney_client,
        {
            "start": "2026-11-02T00:00:00+11:00",
            "end": "2026-11-30T00:00:00+11:00",
            "granularity": "week",
            "rolling_window": 3,
        },
    )
    assert [b["period"] for b in buckets] == [
        "2026-11-02",
        "2026-11-09",
        "2026-11-16",
        "2026-11-23",
    ]
    assert [float(b["totals"]["energy"]) for b in buckets] == [0, 3, 0, 0]
    assert [Decimal(b["rolling"]["energy"]) for b in buckets] == _decimals(2, 2, 1, 1)


def test_api_rolling_history_crosses_a_dst_change(sydney_client) -> None:
    """Sydney's DST starts Sun 4 Oct 2026. Late that Sunday is the history week of 28 Sep;
    early on Monday 5 Oct is the window's first week."""
    _mk_event(sydney_client, "2026-10-04T23:30:00+11:00", "2026-10-04T23:45:00+11:00", "3")
    _mk_event(sydney_client, "2026-10-05T00:30:00+11:00", "2026-10-05T00:45:00+11:00", "3")
    buckets = _get(
        sydney_client,
        {
            "start": "2026-10-05T00:00:00+11:00",
            "end": "2026-10-26T00:00:00+11:00",
            "granularity": "week",
            "rolling_window": 3,
        },
    )
    assert [b["period"] for b in buckets] == ["2026-10-05", "2026-10-12", "2026-10-19"]
    assert [float(b["totals"]["energy"]) for b in buckets] == [3, 0, 0]
    # The weeks of 21 Sep (0) and 28 Sep (3) are the history of the first average.
    assert [Decimal(b["rolling"]["energy"]) for b in buckets] == _decimals(2, 2, 1)


def test_api_rolling_counts_only_the_window_part_of_a_cut_week(auth_client) -> None:
    """From a Thursday, Monday's event is outside both the first week's bar and its average."""
    _mk_event(auth_client, "2025-12-30T09:00:00+00:00", "2025-12-30T10:00:00+00:00", "3")
    # A Monday event outside the window; large-ish but still on the -5..+5 scale.
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "5")
    _mk_event(auth_client, "2026-01-09T09:00:00+00:00", "2026-01-09T10:00:00+00:00", "3")
    buckets = _get(
        auth_client,
        {
            "start": "2026-01-08T00:00:00+00:00",
            "end": "2026-01-22T00:00:00+00:00",
            "granularity": "week",
            "rolling_window": 2,
        },
    )
    assert [b["period"] for b in buckets] == ["2026-01-05", "2026-01-12", "2026-01-19"]
    assert [float(b["totals"]["energy"]) for b in buckets] == [3, 0, 0]
    # History week of 29 Dec (3), then 3, 0, 0.
    assert [Decimal(b["rolling"]["energy"]) for b in buckets] == _decimals(3, "1.5", 0)


def test_api_rolling_ignores_other_users_events(client) -> None:
    register_and_login(client, "other@example.com")
    _mk_event(client, "2025-12-30T09:00:00+00:00", "2025-12-30T10:00:00+00:00", "4")  # history
    _mk_event(client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "4")
    register_and_login(client, "owner@example.com")
    buckets = _get(client, {**WINDOW, "granularity": "day", "rolling_window": 7})
    assert {Decimal(b["rolling"]["energy"]) for b in buckets} == {Decimal(0)}


def test_api_longest_rolling_window_reaches_far_back(auth_client) -> None:
    """365 yearly periods means 364 years of history before 2026."""
    _mk_event(auth_client, "2026-03-02T09:00:00+00:00", "2026-03-02T10:00:00+00:00", "5")
    params = {
        "start": "2026-01-01T00:00:00+00:00",
        "end": "2027-01-01T00:00:00+00:00",
        "granularity": "year",
        "rolling_window": 365,
    }
    [bucket] = _get(auth_client, params)
    # The single 5-energy year averaged over the full 365-period window.
    assert Decimal(bucket["rolling"]["energy"]) == Decimal("5") / Decimal("365")


def test_api_rolling_history_before_year_one_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/aggregates",
        params={
            "start": "0100-01-01T00:00:00+00:00",
            "end": "0101-01-01T00:00:00+00:00",
            "granularity": "year",
            "rolling_window": 365,
        },
    )
    assert resp.status_code == 400


def test_api_rolling_absent_when_not_requested(auth_client) -> None:
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "1")
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "day"})
    assert all(b["rolling"] is None for b in resp.json())


def test_api_rolling_window_zero_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/aggregates", params={**WINDOW, "granularity": "day", "rolling_window": 0}
    )
    assert resp.status_code == 422
