"""Budget CRUD, per-user isolation, and overload-breach detection."""

from tests.conftest import register_and_login

WINDOW = {"start": "2026-01-01T00:00:00+00:00", "end": "2026-02-01T00:00:00+00:00"}


def _mk_event(client, start, end, energy="0", tag_ids=None):
    payload = {
        "title": "e",
        "start_at": start,
        "end_at": end,
        "costs": [{"resource_key": "energy", "estimated_amount": energy}],
    }
    if tag_ids:
        payload["tag_ids"] = tag_ids
    return client.post("/events", json=payload)


# --- CRUD + isolation ---


def test_create_and_list_budget(auth_client) -> None:
    resp = auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "20"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["resource_key"] == "energy"
    assert body["granularity"] == "week"
    assert float(body["limit_amount"]) == 20.0
    assert body["tag_id"] is None
    assert len(auth_client.get("/budgets").json()) == 1


def test_budgets_require_auth(client) -> None:
    assert client.get("/budgets").status_code == 401


def test_negative_limit_rejected(auth_client) -> None:
    resp = auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "-5"},
    )
    assert resp.status_code == 422


def test_bad_granularity_rejected(auth_client) -> None:
    resp = auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "fortnight", "limit_amount": "5"},
    )
    assert resp.status_code == 422


def test_duplicate_scope_rejected(auth_client) -> None:
    body = {"resource_key": "energy", "granularity": "week", "limit_amount": "20"}
    assert auth_client.post("/budgets", json=body).status_code == 201
    assert auth_client.post("/budgets", json=body).status_code == 409


def test_update_budget(auth_client) -> None:
    bid = auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "20"},
    ).json()["id"]
    resp = auth_client.put(
        f"/budgets/{bid}",
        json={"resource_key": "money", "granularity": "month", "limit_amount": "500"},
    )
    assert resp.status_code == 200
    assert resp.json()["resource_key"] == "money"
    assert resp.json()["granularity"] == "month"


def test_delete_budget(auth_client) -> None:
    bid = auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "20"},
    ).json()["id"]
    assert auth_client.delete(f"/budgets/{bid}").status_code == 204
    assert auth_client.get("/budgets").json() == []


def test_budget_isolation_between_users(client) -> None:
    register_and_login(client, "a@example.com")
    bid = client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "20"},
    ).json()["id"]
    # Second user cannot see or touch the first user's budget.
    register_and_login(client, "b@example.com")
    assert client.get("/budgets").json() == []
    assert client.get(f"/budgets/{bid}").status_code in (404, 405)  # no GET-one route -> 405
    assert (
        client.put(
            f"/budgets/{bid}",
            json={"resource_key": "energy", "granularity": "week", "limit_amount": "1"},
        ).status_code
        == 404
    )
    assert client.delete(f"/budgets/{bid}").status_code == 404


def test_tag_scope_must_be_owned(client) -> None:
    register_and_login(client, "a@example.com")
    tag_id = client.post("/tags", json={"name": "Family"}).json()["id"]
    register_and_login(client, "b@example.com")
    resp = client.post(
        "/budgets",
        json={
            "resource_key": "energy",
            "granularity": "week",
            "limit_amount": "10",
            "tag_id": tag_id,
        },
    )
    assert resp.status_code == 400


def test_tag_delete_cascades_budget(auth_client) -> None:
    tag_id = auth_client.post("/tags", json={"name": "Family"}).json()["id"]
    auth_client.post(
        "/budgets",
        json={
            "resource_key": "energy",
            "granularity": "week",
            "limit_amount": "10",
            "tag_id": tag_id,
        },
    )
    assert len(auth_client.get("/budgets").json()) == 1
    auth_client.delete(f"/tags/{tag_id}")
    assert auth_client.get("/budgets").json() == []


# --- breach detection via /aggregates?include_breaches ---


def test_global_breach_flagged(auth_client) -> None:
    auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "month", "limit_amount": "5"},
    )
    # 8 energy in January (two events on the -5..+5 scale) -> over the 5 limit.
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "4")
    _mk_event(auth_client, "2026-01-06T09:00:00+00:00", "2026-01-06T10:00:00+00:00", "4")
    resp = auth_client.get(
        "/aggregates",
        params={**WINDOW, "granularity": "month", "include_breaches": "true"},
    )
    bucket = resp.json()[0]
    assert bucket["breaches"] is not None
    breach = bucket["breaches"][0]
    assert breach["resource_key"] == "energy"
    assert float(breach["limit"]) == 5.0
    assert float(breach["actual"]) == 8.0
    assert float(breach["overage"]) == 3.0
    assert breach["tag"] is None


def test_no_breach_when_under_limit(auth_client) -> None:
    auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "month", "limit_amount": "100"},
    )
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "4")
    resp = auth_client.get(
        "/aggregates",
        params={**WINDOW, "granularity": "month", "include_breaches": "true"},
    )
    assert resp.json()[0]["breaches"] is None


def test_breaches_absent_without_flag(auth_client) -> None:
    auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "month", "limit_amount": "5"},
    )
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "4")
    resp = auth_client.get("/aggregates", params={**WINDOW, "granularity": "month"})
    assert resp.json()[0]["breaches"] is None


def test_tag_scoped_breach(auth_client) -> None:
    fam = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    auth_client.post(
        "/budgets",
        json={
            "resource_key": "energy",
            "granularity": "month",
            "limit_amount": "3",
            "tag_id": fam,
        },
    )
    # Family event: 5 energy (over 3). Untagged event: 4 energy (no family budget).
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "5", [fam])
    _mk_event(auth_client, "2026-01-06T09:00:00+00:00", "2026-01-06T10:00:00+00:00", "4")
    resp = auth_client.get(
        "/aggregates",
        params={**WINDOW, "granularity": "month", "include_breaches": "true"},
    )
    bucket = resp.json()[0]
    breaches = bucket["breaches"]
    assert len(breaches) == 1
    assert breaches[0]["tag"] == "Family"
    assert float(breaches[0]["actual"]) == 5.0
    # by_tag was only needed for evaluation and is suppressed (group_by not requested).
    assert bucket["by_tag"] is None


def test_granularity_mismatch_no_breach(auth_client) -> None:
    # Budget is weekly; request is monthly -> the weekly budget does not apply.
    auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "1"},
    )
    _mk_event(auth_client, "2026-01-05T09:00:00+00:00", "2026-01-05T10:00:00+00:00", "4")
    resp = auth_client.get(
        "/aggregates",
        params={**WINDOW, "granularity": "month", "include_breaches": "true"},
    )
    assert resp.json()[0]["breaches"] is None


def test_weekly_budget_uses_the_users_local_week(auth_client) -> None:
    """Mon 08:00 and Sun 20:00 in Sydney share a local week, though UTC splits them."""
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    auth_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "5"},
    )
    _mk_event(auth_client, "2026-11-09T08:00:00+11:00", "2026-11-09T09:00:00+11:00", "3")
    _mk_event(auth_client, "2026-11-15T20:00:00+11:00", "2026-11-15T21:00:00+11:00", "3")
    resp = auth_client.get(
        "/aggregates",
        params={
            "start": "2026-11-01T00:00:00+11:00",
            "end": "2026-12-01T00:00:00+11:00",
            "granularity": "week",
            "include_breaches": "true",
        },
    )
    loaded = [b for b in resp.json() if b["occurrence_count"]]
    assert [(b["period"], float(b["totals"]["energy"])) for b in loaded] == [("2026-11-09", 6.0)]
    assert float(loaded[0]["breaches"][0]["actual"]) == 6.0
    # The empty weeks around it come back too, and an empty week is never over budget.
    assert all(b["breaches"] is None for b in resp.json() if not b["occurrence_count"])
