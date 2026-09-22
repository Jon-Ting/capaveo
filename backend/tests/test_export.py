"""CSV export tests."""

import csv
import io


def test_export_requires_auth(client) -> None:
    assert client.get("/events/export.csv").status_code == 401


def test_export_headers_and_content(auth_client) -> None:
    tid = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    auth_client.post(
        "/events",
        json={
            "title": "Client meeting",
            "start_at": "2026-01-05T09:00:00+00:00",
            "end_at": "2026-01-05T11:00:00+00:00",
            "rrule": "FREQ=WEEKLY",
            "costs": [
                {"resource_key": "energy", "estimated_amount": "3", "actual_amount": "5"},
                {"resource_key": "money", "estimated_amount": "40"},
            ],
            "tag_ids": [tid],
        },
    )
    resp = auth_client.get("/events/export.csv")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]

    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert len(rows) == 1
    row = rows[0]
    assert row["title"] == "Client meeting"
    assert row["duration_hours"] == "2.0"
    assert row["rrule"] == "FREQ=WEEKLY"
    assert row["energy_estimated"] == "3.00"
    assert row["energy_actual"] == "5.00"
    assert row["money_estimated"] == "40.00"
    assert row["money_actual"] == ""  # not logged
    assert row["tags"] == "Family"


def test_export_empty(auth_client) -> None:
    resp = auth_client.get("/events/export.csv")
    assert resp.status_code == 200
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert rows == []


def test_export_isolation(client) -> None:
    from tests.conftest import register_and_login

    register_and_login(client, "a@example.com")
    client.post(
        "/events",
        json={
            "title": "A-event",
            "start_at": "2026-01-05T09:00:00+00:00",
            "end_at": "2026-01-05T10:00:00+00:00",
        },
    )
    client.post("/auth/logout")
    client.cookies.clear()

    register_and_login(client, "b@example.com")
    rows = list(csv.DictReader(io.StringIO(client.get("/events/export.csv").text)))
    assert rows == []  # B sees none of A's events
