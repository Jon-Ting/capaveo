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


def test_weekly_aggregate_sums_resources(auth_client) -> None:
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T11:00:00+00:00", "3", "50")
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "week"})
    assert resp.status_code == 200
    buckets = resp.json()
    assert len(buckets) == 1
    b = buckets[0]
    assert b["period"] == "2026-01-05"
    assert float(b["totals"]["time"]) == 2.0
    assert float(b["totals"]["energy"]) == 3.0
    assert float(b["totals"]["money"]) == 50.0
    assert b["by_tag"] is None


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
        assert [(b["period"], float(b["totals"]["energy"])) for b in buckets] == [(period, 3.0)]


def test_bad_window_rejected(auth_client) -> None:
    resp = auth_client.get(
        "/aggregates",
        params={"start": "2026-02-01T00:00:00+00:00", "end": "2026-01-01T00:00:00+00:00"},
    )
    assert resp.status_code == 400


def test_invalid_granularity_rejected(auth_client) -> None:
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "fortnight"})
    assert resp.status_code == 422


def test_empty_window_returns_empty(auth_client) -> None:
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "week"})
    assert resp.status_code == 200
    assert resp.json() == []
