"""Event CRUD, cost, tag, and isolation tests."""

from tests.conftest import register_and_login

EVENT = {
    "title": "Client meeting",
    "start_at": "2026-01-05T09:00:00+00:00",
    "end_at": "2026-01-05T11:00:00+00:00",
    "costs": [
        {"resource_key": "energy", "estimated_amount": "3"},
        {"resource_key": "money", "estimated_amount": "50.00"},
    ],
}


def test_events_require_auth(client) -> None:
    assert client.get("/events").status_code == 401
    assert client.post("/events", json=EVENT).status_code == 401


def test_create_event_with_costs(auth_client) -> None:
    resp = auth_client.post("/events", json=EVENT)
    assert resp.status_code == 201
    body = resp.json()
    assert body["title"] == "Client meeting"
    # Time derived from a 2-hour duration.
    assert body["duration_hours"] == 2.0
    costs = {c["resource_key"]: c["estimated_amount"] for c in body["costs"]}
    assert costs == {"energy": "3.00", "money": "50.00"}
    # Estimates only: actuals are logged per occurrence (/events/{id}/actuals).
    assert all("actual_amount" not in c for c in body["costs"])


def test_negative_energy_allowed(auth_client) -> None:
    payload = {**EVENT, "costs": [{"resource_key": "energy", "estimated_amount": "-4"}]}
    resp = auth_client.post("/events", json=payload)
    assert resp.status_code == 201
    assert resp.json()["costs"][0]["estimated_amount"] == "-4.00"


def test_negative_money_rejected(auth_client) -> None:
    payload = {**EVENT, "costs": [{"resource_key": "money", "estimated_amount": "-1"}]}
    assert auth_client.post("/events", json=payload).status_code == 422


def test_time_not_accepted_as_cost(auth_client) -> None:
    payload = {**EVENT, "costs": [{"resource_key": "time", "estimated_amount": "5"}]}
    assert auth_client.post("/events", json=payload).status_code == 422


def test_end_before_start_rejected(auth_client) -> None:
    payload = {
        **EVENT,
        "start_at": "2026-01-05T11:00:00+00:00",
        "end_at": "2026-01-05T09:00:00+00:00",
    }
    assert auth_client.post("/events", json=payload).status_code == 422


def test_read_update_delete(auth_client) -> None:
    eid = auth_client.post("/events", json=EVENT).json()["id"]

    assert auth_client.get(f"/events/{eid}").status_code == 200

    updated = {**EVENT, "title": "Renamed", "costs": [], "tag_ids": []}
    put = auth_client.put(f"/events/{eid}", json=updated)
    assert put.status_code == 200
    assert put.json()["title"] == "Renamed"
    assert put.json()["costs"] == []

    assert auth_client.delete(f"/events/{eid}").status_code == 204
    assert auth_client.get(f"/events/{eid}").status_code == 404


def test_event_zone_defaults_to_the_users(auth_client) -> None:
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    assert auth_client.post("/events", json=EVENT).json()["tz"] == "Australia/Sydney"
    explicit = auth_client.post("/events", json={**EVENT, "tz": "America/Chicago"})
    assert explicit.json()["tz"] == "America/Chicago"


def test_unknown_event_zone_rejected(auth_client) -> None:
    resp = auth_client.post("/events", json={**EVENT, "tz": "Mars/Base"})
    assert resp.status_code == 422
    assert "Unknown time zone" in resp.text


def test_update_keeps_the_zone_when_omitted(auth_client) -> None:
    eid = auth_client.post("/events", json={**EVENT, "tz": "Australia/Sydney"}).json()["id"]
    renamed = auth_client.put(f"/events/{eid}", json={**EVENT, "title": "Renamed"})
    assert renamed.json()["tz"] == "Australia/Sydney"
    moved = auth_client.put(f"/events/{eid}", json={**EVENT, "tz": "America/Chicago"})
    assert moved.json()["tz"] == "America/Chicago"


def test_create_with_tag(auth_client) -> None:
    tag_id = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    payload = {**EVENT, "tag_ids": [tag_id]}
    resp = auth_client.post("/events", json=payload)
    assert resp.status_code == 201
    tags = resp.json()["tags"]
    assert len(tags) == 1
    assert tags[0]["name"] == "Family"
    assert tags[0]["kind"] == "people"


def test_cannot_use_another_users_tag(client) -> None:
    # User A creates a tag.
    register_and_login(client, "a@example.com")
    other_tag = client.post("/tags", json={"name": "Work"}).json()["id"]
    client.post("/auth/logout")
    client.cookies.clear()

    # User B tries to attach A's tag.
    register_and_login(client, "b@example.com")
    payload = {**EVENT, "tag_ids": [other_tag]}
    assert client.post("/events", json=payload).status_code == 400


def test_event_isolation_between_users(client) -> None:
    register_and_login(client, "a@example.com")
    eid = client.post("/events", json=EVENT).json()["id"]
    client.post("/auth/logout")
    client.cookies.clear()

    register_and_login(client, "b@example.com")
    assert client.get("/events").json() == []
    assert client.get(f"/events/{eid}").status_code == 404
    assert client.put(f"/events/{eid}", json=EVENT).status_code == 404
    assert client.delete(f"/events/{eid}").status_code == 404


def test_duplicate_tag_name_rejected(auth_client) -> None:
    assert auth_client.post("/tags", json={"name": "Dup"}).status_code == 201
    assert auth_client.post("/tags", json={"name": "Dup"}).status_code == 409
