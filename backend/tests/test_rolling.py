"""Rolling / cumulative load: apply_rolling service + /aggregates?rolling_window API."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.schemas.event import CostOut, OccurrenceOut
from app.services.aggregation import aggregate, apply_rolling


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


def test_rolling_sums_trailing_buckets() -> None:
    # Three consecutive days, energy 1/2/4.
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy=1),
        _occ(_dt(2026, 1, 6), 1.0, energy=2),
        _occ(_dt(2026, 1, 7), 1.0, energy=4),
    ]
    buckets = apply_rolling(aggregate(occ, "day"), window=2)
    rolling = [b.rolling.energy for b in buckets]
    # trailing-2: [1, 1+2=3, 2+4=6]
    assert rolling == [Decimal("1"), Decimal("3"), Decimal("6")]


def test_rolling_window_larger_than_series_is_cumulative() -> None:
    occ = [_occ(_dt(2026, 1, 5), 1.0, energy=1), _occ(_dt(2026, 1, 6), 1.0, energy=2)]
    buckets = apply_rolling(aggregate(occ, "day"), window=30)
    assert [b.rolling.energy for b in buckets] == [Decimal("1"), Decimal("3")]


def test_rolling_preserves_energy_sign() -> None:
    occ = [
        _occ(_dt(2026, 1, 5), 1.0, energy=5),
        _occ(_dt(2026, 1, 6), 1.0, energy=-3),  # restorative
    ]
    buckets = apply_rolling(aggregate(occ, "day"), window=2)
    assert buckets[1].rolling.energy == Decimal("2")  # 5 + (-3)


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


def test_api_rolling_window_adds_running_totals(auth_client) -> None:
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "1")
    _mk_event(auth_client, "2026-01-06T09:00:00+00:00", "2026-01-06T10:00:00+00:00", "2")
    resp = auth_client.get(
        "/aggregates", params={**WINDOW, "granularity": "day", "rolling_window": 7}
    )
    assert resp.status_code == 200
    rolling = {b["period"]: float(b["rolling"]["energy"]) for b in resp.json()}
    assert (rolling["2026-01-05"], rolling["2026-01-06"]) == (1.0, 3.0)


def test_api_rolling_absent_when_not_requested(auth_client) -> None:
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "1")
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "day"})
    assert resp.json()[0]["rolling"] is None


def test_api_rolling_window_zero_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/aggregates", params={**WINDOW, "granularity": "day", "rolling_window": 0}
    )
    assert resp.status_code == 422
