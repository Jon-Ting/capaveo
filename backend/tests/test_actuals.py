"""Optional actual-cost logging tests."""

PAST_EVENT = {
    "title": "Past meeting",
    "start_at": "2026-01-05T09:00:00+00:00",
    "end_at": "2026-01-05T11:00:00+00:00",
    "costs": [
        {"resource_key": "energy", "estimated_amount": "5"},
        {"resource_key": "money", "estimated_amount": "40"},
    ],
}


def test_actuals_default_null(auth_client) -> None:
    resp = auth_client.post("/events", json=PAST_EVENT)
    assert resp.status_code == 201
    assert all(c["actual_amount"] is None for c in resp.json()["costs"])


def test_log_actuals_via_update(auth_client) -> None:
    eid = auth_client.post("/events", json=PAST_EVENT).json()["id"]
    updated = {
        **PAST_EVENT,
        "costs": [
            {"resource_key": "energy", "estimated_amount": "5", "actual_amount": "8"},
            {"resource_key": "money", "estimated_amount": "40", "actual_amount": "55"},
        ],
    }
    resp = auth_client.put(f"/events/{eid}", json=updated)
    assert resp.status_code == 200
    costs = {c["resource_key"]: c for c in resp.json()["costs"]}
    assert costs["energy"]["actual_amount"] == "8.00"
    assert costs["money"]["actual_amount"] == "55.00"
    # Estimates unchanged.
    assert costs["energy"]["estimated_amount"] == "5.00"


def test_actuals_optional_partial(auth_client) -> None:
    """Logging an actual on one resource but not another is allowed."""
    eid = auth_client.post("/events", json=PAST_EVENT).json()["id"]
    updated = {
        **PAST_EVENT,
        "costs": [
            {"resource_key": "energy", "estimated_amount": "5", "actual_amount": "6"},
            {"resource_key": "money", "estimated_amount": "40"},
        ],
    }
    costs = {
        c["resource_key"]: c
        for c in auth_client.put(f"/events/{eid}", json=updated).json()["costs"]
    }
    assert costs["energy"]["actual_amount"] == "6.00"
    assert costs["money"]["actual_amount"] is None


def test_negative_energy_actual_allowed(auth_client) -> None:
    eid = auth_client.post("/events", json=PAST_EVENT).json()["id"]
    updated = {
        **PAST_EVENT,
        "costs": [{"resource_key": "energy", "estimated_amount": "5", "actual_amount": "-2"}],
    }
    costs = auth_client.put(f"/events/{eid}", json=updated).json()["costs"]
    assert costs[0]["actual_amount"] == "-2.00"


def test_negative_money_actual_rejected(auth_client) -> None:
    eid = auth_client.post("/events", json=PAST_EVENT).json()["id"]
    updated = {
        **PAST_EVENT,
        "costs": [{"resource_key": "money", "estimated_amount": "40", "actual_amount": "-1"}],
    }
    assert auth_client.put(f"/events/{eid}", json=updated).status_code == 422
