"""CSV import: round-trip, per-row validation, tag matching, guardrails, isolation."""

import io

import pytest

from app.services.csv_export import CSV_HEADERS

HEADER_LINE = ",".join(CSV_HEADERS)


def _upload(client, text: str):
    return client.post(
        "/events/import.csv",
        files={"file": ("events.csv", io.BytesIO(text.encode("utf-8")), "text/csv")},
    )


def _row(
    title="Meeting",
    start="2026-01-05T09:00:00+00:00",
    end="2026-01-05T11:00:00+00:00",
    all_day="False",
    tz="UTC",
    rrule="",
    duration="2.0",
    energy_est="3",
    energy_act="",
    money_est="40",
    money_act="",
    tags="",
):
    return ",".join(
        [
            title,
            "",
            start,
            end,
            all_day,
            tz,
            rrule,
            duration,
            energy_est,
            energy_act,
            money_est,
            money_act,
            tags,
        ]
    )


def test_import_requires_auth(client) -> None:
    assert _upload(client, HEADER_LINE + "\n").status_code == 401


def test_import_happy_path(auth_client) -> None:
    csv_text = HEADER_LINE + "\n" + _row(tags="Family;Work") + "\n"
    resp = _upload(auth_client, csv_text)
    assert resp.status_code == 200
    body = resp.json()
    assert body["imported"] == 1
    assert body["skipped"] == 0
    # The event and its tags were created.
    events = auth_client.get("/events").json()
    assert len(events) == 1
    assert {t["name"] for t in events[0]["tags"]} == {"Family", "Work"}
    costs = {c["resource_key"]: c for c in events[0]["costs"]}
    assert costs["energy"]["estimated_amount"] == "3.00"
    assert costs["money"]["estimated_amount"] == "40.00"


def test_export_then_import_round_trips(auth_client) -> None:
    tid = auth_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    auth_client.post(
        "/events",
        json={
            "title": "Client meeting",
            "start_at": "2026-01-05T09:00:00+00:00",
            "end_at": "2026-01-05T11:00:00+00:00",
            "rrule": "FREQ=WEEKLY",
            "costs": [{"resource_key": "energy", "estimated_amount": "3", "actual_amount": "5"}],
            "tag_ids": [tid],
        },
    )
    exported = auth_client.get("/events/export.csv").text
    # Import the exported CSV into a second, clean user.
    from tests.conftest import register_and_login

    auth_client.post("/auth/logout")
    auth_client.cookies.clear()
    register_and_login(auth_client, "b@example.com")
    resp = _upload(auth_client, exported)
    assert resp.status_code == 200
    assert resp.json()["imported"] == 1
    ev = auth_client.get("/events").json()[0]
    assert ev["title"] == "Client meeting"
    assert ev["rrule"] == "FREQ=WEEKLY"
    assert {t["name"] for t in ev["tags"]} == {"Family"}


@pytest.mark.parametrize("text", ["=1+1", "-2 days", "'Twas", "'=x", "Lunch"])
def test_formula_escaped_text_round_trips(auth_client, text: str) -> None:
    """Escaped title, description and tags import unchanged; a negative energy stays a number."""
    from tests.conftest import register_and_login

    tag_ids = [auth_client.post("/tags", json={"name": n}).json()["id"] for n in (text, "Family")]
    auth_client.post(
        "/events",
        json={
            "title": text,
            "description": text,
            "start_at": "2026-01-05T09:00:00+00:00",
            "end_at": "2026-01-05T10:00:00+00:00",
            "costs": [{"resource_key": "energy", "estimated_amount": "-2"}],
            "tag_ids": tag_ids,
        },
    )
    exported = auth_client.get("/events/export.csv").text
    # Import into a second, clean user so tags are created from the CSV text.
    auth_client.post("/auth/logout")
    auth_client.cookies.clear()
    register_and_login(auth_client, "b@example.com")
    assert _upload(auth_client, exported).json()["imported"] == 1
    ev = auth_client.get("/events").json()[0]
    assert ev["title"] == text
    assert ev["description"] == text
    assert {t["name"] for t in ev["tags"]} == {text, "Family"}
    costs = {c["resource_key"]: c for c in ev["costs"]}
    assert costs["energy"]["estimated_amount"] == "-2.00"


def test_import_keeps_a_plain_leading_apostrophe(auth_client) -> None:
    csv_text = HEADER_LINE + "\n" + _row(title="'Twas", tags="'Twas") + "\n"
    assert _upload(auth_client, csv_text).json()["imported"] == 1
    ev = auth_client.get("/events").json()[0]
    assert ev["title"] == "'Twas"
    assert [t["name"] for t in ev["tags"]] == ["'Twas"]


def test_import_zone_cell(auth_client) -> None:
    """A valid tz cell is kept, a blank one means the user's zone, and junk skips the row."""
    auth_client.patch("/auth/me", json={"timezone": "Australia/Sydney"})
    rows = [
        _row(title="Chicago", tz="America/Chicago"),
        _row(title="Blank", tz=""),
        _row(title="Junk", tz="=HYPERLINK(1)"),
    ]
    body = _upload(auth_client, "\n".join([HEADER_LINE, *rows]) + "\n").json()
    assert body["imported"] == 2
    assert [e["row"] for e in body["errors"]] == [3]
    assert "Unknown time zone" in body["errors"][0]["reason"]
    zones = {e["title"]: e["tz"] for e in auth_client.get("/events").json()}
    assert zones == {"Chicago": "America/Chicago", "Blank": "Australia/Sydney"}


def test_bad_row_skipped_with_reason(auth_client) -> None:
    good = _row(title="Good")
    bad_dates = _row(title="Bad", start="not-a-date")
    end_before_start = _row(
        title="Backwards",
        start="2026-01-05T11:00:00+00:00",
        end="2026-01-05T09:00:00+00:00",
    )
    csv_text = "\n".join([HEADER_LINE, good, bad_dates, end_before_start]) + "\n"
    body = _upload(auth_client, csv_text).json()
    assert body["imported"] == 1
    assert body["skipped"] == 2
    rows = {e["row"] for e in body["errors"]}
    assert rows == {2, 3}  # data rows 2 and 3
    # Only the good event was created.
    assert len(auth_client.get("/events").json()) == 1


def test_negative_money_row_rejected(auth_client) -> None:
    csv_text = HEADER_LINE + "\n" + _row(money_est="-5") + "\n"
    body = _upload(auth_client, csv_text).json()
    assert body["imported"] == 0
    assert body["skipped"] == 1


def test_missing_columns_rejected(auth_client) -> None:
    resp = _upload(auth_client, "title,start_at\nx,2026-01-05T09:00:00+00:00\n")
    assert resp.status_code == 400
    assert "missing required columns" in resp.json()["detail"].lower()


def test_oversized_file_rejected(auth_client) -> None:
    big = HEADER_LINE + "\n" + ("x" * 1_000_001)
    resp = _upload(auth_client, big)
    assert resp.status_code == 400
    assert "limit" in resp.json()["detail"].lower()


def test_import_reuses_existing_tag(auth_client) -> None:
    auth_client.post("/tags", json={"name": "Family", "kind": "people"})
    csv_text = HEADER_LINE + "\n" + _row(tags="Family") + "\n"
    assert _upload(auth_client, csv_text).json()["imported"] == 1
    # No duplicate tag created.
    tags = auth_client.get("/tags").json()
    assert len([t for t in tags if t["name"] == "Family"]) == 1
