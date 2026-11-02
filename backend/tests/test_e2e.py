"""End-to-end happy path: register -> create -> view -> aggregate -> export."""

import csv
import io


def test_full_happy_path(client) -> None:
    # Register + login.
    creds = {"email": "e2e@example.com", "password": "supersecret1"}
    assert client.post("/auth/register", json=creds).status_code == 201
    assert client.post("/auth/login", json=creds).status_code == 200

    # Create a tag and a recurring event that carries energy + money.
    tag_id = client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    create = client.post(
        "/events",
        json={
            "title": "Weekly dinner",
            "start_at": "2026-01-05T18:00:00+00:00",
            "end_at": "2026-01-05T20:00:00+00:00",
            "rrule": "FREQ=WEEKLY",
            "costs": [
                {"resource_key": "energy", "estimated_amount": "-2"},
                {"resource_key": "money", "estimated_amount": "30"},
            ],
            "tag_ids": [tag_id],
        },
    )
    assert create.status_code == 201

    # Occurrences expand the recurrence within the window.
    occ = client.get(
        "/events/occurrences",
        params={"start": "2026-01-01T00:00:00+00:00", "end": "2026-01-31T23:59:59+00:00"},
    ).json()
    assert len(occ) == 4  # 4 Mondays in Jan 2026
    assert all(o["is_recurring"] for o in occ)

    # Aggregate reflects the recurrence per occurrence.
    buckets = client.get(
        "/aggregates",
        params={
            "start": "2026-01-01T00:00:00+00:00",
            "end": "2026-01-31T23:59:59+00:00",
            "granularity": "month",
        },
    ).json()
    assert len(buckets) == 1
    assert float(buckets[0]["totals"]["time"]) == 8.0  # 4 x 2h
    assert float(buckets[0]["totals"]["energy"]) == -8.0  # 4 x -2
    assert float(buckets[0]["totals"]["money"]) == 120.0  # 4 x 30

    # Export's events section contains the event.
    export = client.get("/events/export.csv")
    assert export.status_code == 200
    event_lines = []
    for line in export.text.splitlines():
        if line.strip() == "" or line.strip().startswith("#"):
            break
        event_lines.append(line)
    rows = list(csv.DictReader(io.StringIO("\n".join(event_lines))))
    assert len(rows) == 1
    assert rows[0]["title"] == "Weekly dinner"
    assert rows[0]["tags"] == "Family"
