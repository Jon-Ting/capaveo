"""API tests for the /aggregates endpoint."""

WINDOW = {"start": "2026-01-01T00:00:00+00:00", "end": "2026-02-01T00:00:00+00:00"}


def _mk_event(client, start, end, energy="0", money="0", rrule=None, tag_ids=None):
    payload = {
        "title": "e",
        "start_at": start,
        "end_at": end,
        "costs": [
            {"resource_key": "energy", "estimated_amount": energy},
            {"resource_key": "money", "estimated_amount": money},
        ],
    }
    if rrule:
        payload["rrule"] = rrule
    if tag_ids:
        payload["tag_ids"] = tag_ids
    return client.post("/events", json=payload)


def test_aggregates_require_auth(client) -> None:
    assert client.get("/aggregates", params={**WINDOW, "granularity": "week"}).status_code == 401


def _loaded(buckets):
    """The buckets with at least one occurrence."""
    return [b for b in buckets if b["occurrence_count"]]


def test_weekly_aggregate_sums_resources(auth_client) -> None:
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T11:00:00+00:00", "3", "50")
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "week"})
    assert resp.status_code == 200
    [b] = _loaded(resp.json())
    assert b["period"] == "2026-01-05"
    assert b["occurrence_count"] == 1
    assert float(b["totals"]["time"]) == 2.0
    assert float(b["totals"]["energy"]) == 3.0
    assert float(b["totals"]["money"]) == 50.0
    assert b["by_tag"] is None


def test_every_period_in_the_window_is_returned(auth_client) -> None:
    """Weeks without events come back as zeros, so a chart's axis never skips one."""
    _mk_event(auth_client, "2026-01-14T09:00:00+00:00", "2026-01-14T10:00:00+00:00", "3")
    buckets = auth_client.get("/aggregates", params={**WINDOW, "granularity": "week"}).json()
    # Thu 1 Jan is in the week of Mon 29 Dec; the window ends before Sun 1 Feb.
    assert [b["period"] for b in buckets] == [
        "2025-12-29",
        "2026-01-05",
        "2026-01-12",
        "2026-01-19",
        "2026-01-26",
    ]
    assert [float(b["totals"]["energy"]) for b in buckets] == [0, 0, 3, 0, 0]
    assert [b["occurrence_count"] for b in buckets] == [0, 0, 1, 0, 0]
    # An empty period has the same shape as a period whose events logged no actuals.
    empty = buckets[0]
    assert {k: float(v) for k, v in empty["totals"].items()} == {
        "time": 0,
        "energy": 0,
        "money": 0,
        "energy_draining": 0,
        "energy_restorative": 0,
    }
    assert empty["actual"] == {"energy": None, "money": None}
    assert empty["variance"] == {"energy": None, "money": None}
    assert empty["rolling"] is None
    assert empty["by_tag"] is None


def test_empty_periods_have_an_empty_tag_breakdown(auth_client) -> None:
    _mk_event(auth_client, "2026-01-14T09:00:00+00:00", "2026-01-14T10:00:00+00:00", "3")
    buckets = auth_client.get(
        "/aggregates", params={**WINDOW, "granularity": "week", "group_by": "tag"}
    ).json()
    assert [len(b["by_tag"]) for b in buckets] == [0, 0, 1, 0, 0]


def test_filled_periods_are_the_users_local_periods(sydney_client) -> None:
    """In Sydney, November has 30 local days and touches 6 local weeks (Sun 1 Nov is in the
    week of Mon 26 Oct), across a window given in UTC."""
    window = {"start": "2026-10-31T13:00:00Z", "end": "2026-11-30T13:00:00Z"}
    days = sydney_client.get("/aggregates", params={**window, "granularity": "day"}).json()
    assert len(days) == 30
    assert (days[0]["period"], days[-1]["period"]) == ("2026-11-01", "2026-11-30")
    weeks = sydney_client.get("/aggregates", params={**window, "granularity": "week"}).json()
    assert [b["period"] for b in weeks] == [
        "2026-10-26",
        "2026-11-02",
        "2026-11-09",
        "2026-11-16",
        "2026-11-23",
        "2026-11-30",
    ]


def test_filled_days_cross_a_dst_change_without_gaps_or_repeats(sydney_client) -> None:
    """Sydney's DST starts Sun 4 Oct 2026; that local day is 23 hours long."""
    window = {"start": "2026-10-01T00:00:00+10:00", "end": "2026-10-08T00:00:00+11:00"}
    days = sydney_client.get("/aggregates", params={**window, "granularity": "day"}).json()
    assert [b["period"] for b in days] == [f"2026-10-0{d}" for d in range(1, 8)]


def test_an_event_exactly_at_the_window_end_belongs_to_the_next_window(auth_client) -> None:
    _mk_event(auth_client, "2026-02-01T00:00:00+00:00", "2026-02-01T01:00:00+00:00", "4")
    buckets = auth_client.get("/aggregates", params={**WINDOW, "granularity": "month"}).json()
    assert [(b["period"], b["occurrence_count"]) for b in buckets] == [("2026-01", 0)]


def test_recurring_counted_per_occurrence(auth_client) -> None:
    # Weekly 1h/2-energy standup; 4 Mondays in the window.
    _mk_event(
        auth_client,
        "2026-01-05T09:00:00+00:00",
        "2026-01-05T10:00:00+00:00",
        energy="2",
        rrule="FREQ=WEEKLY;BYDAY=MO",
    )
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "month"})
    buckets = resp.json()
    assert len(buckets) == 1
    assert buckets[0]["period"] == "2026-01"
    # 4 occurrences: 4h time, 8 energy.
    assert float(buckets[0]["totals"]["time"]) == 4.0
    assert float(buckets[0]["totals"]["energy"]) == 8.0


def test_group_by_tag(auth_client) -> None:
    fam = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    _mk_event(
        auth_client,
        "2026-01-05T09:00:00+00:00",
        "2026-01-05T11:00:00+00:00",
        energy="5",
        tag_ids=[fam],
    )
    _mk_event(auth_client, "2026-01-06T09:00:00+00:00", "2026-01-06T10:00:00+00:00", energy="2")
    resp = auth_client.get(
        "/aggregates", params={**WINDOW, "granularity": "month", "group_by": "tag"}
    )
    bucket = resp.json()[0]
    bd = {t["tag"]: t["totals"] for t in bucket["by_tag"]}
    assert set(bd) == {"Family", "(untagged)"}
    assert float(bd["Family"]["energy"]) == 5.0
    assert float(bd["(untagged)"]["energy"]) == 2.0


def test_sydney_monday_morning_counts_on_monday_and_in_its_week(auth_client) -> None:
    """09:00 Monday in Sydney is Sunday 22:00 UTC; the user's zone puts it on Monday."""
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    _mk_event(auth_client, "2026-11-09T09:00:00+11:00", "2026-11-09T10:00:00+11:00", energy="3")
    window = {"start": "2026-11-01T00:00:00+11:00", "end": "2026-12-01T00:00:00+11:00"}
    for granularity, period in [("day", "2026-11-09"), ("week", "2026-11-09")]:
        buckets = auth_client.get(
            "/aggregates", params={**window, "granularity": granularity}
        ).json()
        loaded = _loaded(buckets)
        assert [(b["period"], float(b["totals"]["energy"])) for b in loaded] == [(period, 3.0)]


def test_bad_window_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/aggregates",
        params={"start": "2026-02-01T00:00:00+00:00", "end": "2026-01-01T00:00:00+00:00"},
    )
    assert resp.status_code == 400


def test_invalid_granularity_rejected(auth_client) -> None:
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "fortnight"})
    assert resp.status_code == 422


def test_window_without_events_returns_zero_periods(auth_client) -> None:
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "week"})
    assert resp.status_code == 200
    buckets = resp.json()
    assert len(buckets) == 5
    assert all(b["occurrence_count"] == 0 for b in buckets)
    assert all(float(b["totals"]["energy"]) == 0 for b in buckets)


def test_zero_length_window_returns_no_periods(auth_client) -> None:
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "3")
    instant = "2026-01-05T09:00:00+00:00"
    resp = auth_client.get(
        "/aggregates", params={"start": instant, "end": instant, "granularity": "day"}
    )
    assert resp.status_code == 200
    assert resp.json() == []


def test_window_with_too_many_periods_rejected(auth_client) -> None:
    """Six years of days would be a 2,000-bucket response; six years of months is fine."""
    window = {"start": "2020-01-01T00:00:00+00:00", "end": "2026-01-01T00:00:00+00:00"}
    days = auth_client.get("/aggregates", params={**window, "granularity": "day"})
    assert days.status_code == 400
    assert "1000 periods" in days.json()["detail"]
    months = auth_client.get("/aggregates", params={**window, "granularity": "month"})
    assert months.status_code == 200
    assert len(months.json()) == 72


def test_window_outside_the_supported_dates_rejected(sydney_client) -> None:
    """Local midnight on 1 Jan of year 1 in Sydney is still in year 0 in UTC."""
    resp = sydney_client.get(
        "/aggregates",
        params={
            "start": "0001-01-01T00:00:00+00:00",
            "end": "0001-01-02T00:00:00+00:00",
            "granularity": "day",
        },
    )
    assert resp.status_code == 400
