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


def _actuals(client, event_id: str, occurrence_start: str) -> dict[str, str]:
    resp = client.get(f"/events/{event_id}/actuals", params={"occurrence_start": occurrence_start})
    assert resp.status_code == 200
    return {a["resource_key"]: a["actual_amount"] for a in resp.json()["actuals"]}


def test_export_then_import_round_trips(sydney_client) -> None:
    tid = sydney_client.post("/tags", json={"name": "Family", "kind": "people"}).json()["id"]
    sydney_client.post(
        "/events",
        json={
            "title": "Client meeting",
            "start_at": "2026-01-05T09:00:00+11:00",
            "end_at": "2026-01-05T11:00:00+11:00",
            "rrule": "FREQ=WEEKLY",
            "costs": [{"resource_key": "energy", "estimated_amount": "3"}],
            "tag_ids": [tid],
        },
    )
    one_off = sydney_client.post(
        "/events",
        json={
            "title": "Dinner",
            "start_at": "2026-01-09T19:00:00+11:00",
            "end_at": "2026-01-09T21:00:00+11:00",
        },
    ).json()["id"]
    sydney_client.put(
        f"/events/{one_off}/actuals",
        json={
            "occurrence_start": "2026-01-09T08:00:00Z",
            "actuals": [{"resource_key": "money", "actual_amount": "95.50"}],
        },
    )
    exported = sydney_client.get("/events/export.csv").text
    # Import the exported CSV into a second, clean user.
    from tests.conftest import register_and_login

    sydney_client.post("/auth/logout")
    sydney_client.cookies.clear()
    register_and_login(sydney_client, "b@example.com")
    resp = _upload(sydney_client, exported)
    assert resp.status_code == 200
    assert resp.json()["imported"] == 2
    events = {e["title"]: e for e in sydney_client.get("/events").json()}
    ev = events["Client meeting"]
    assert ev["rrule"] == "FREQ=WEEKLY"
    assert ev["tz"] == "Australia/Sydney"
    assert {t["name"] for t in ev["tags"]} == {"Family"}
    # The one-off event's actual comes back on its start.
    assert _actuals(sydney_client, events["Dinner"]["id"], "2026-01-09T08:00:00Z") == {
        "money": "95.50"
    }


def test_import_puts_a_one_off_rows_actuals_on_its_start(auth_client) -> None:
    csv_text = HEADER_LINE + "\n" + _row(energy_act="5", money_act="55") + "\n"
    assert _upload(auth_client, csv_text).json()["imported"] == 1
    ev = auth_client.get("/events").json()[0]
    assert _actuals(auth_client, ev["id"], "2026-01-05T09:00:00Z") == {
        "energy": "5.00",
        "money": "55.00",
    }


def test_import_puts_a_series_rows_actual_on_its_latest_started_occurrence(auth_client) -> None:
    """An older export's series-wide actual goes on one occurrence, as the migration did."""
    past = _row(
        title="Past",
        start="2025-01-06T09:00:00+00:00",
        end="2025-01-06T10:00:00+00:00",
        rrule="FREQ=WEEKLY;COUNT=4",
        energy_act="5",
    )
    future = _row(
        title="Future",
        start="2099-01-05T09:00:00+00:00",
        end="2099-01-05T10:00:00+00:00",
        rrule="FREQ=WEEKLY",
        energy_act="7",
    )
    assert (
        _upload(auth_client, "\n".join([HEADER_LINE, past, future]) + "\n").json()["imported"] == 2
    )
    ids = {e["title"]: e["id"] for e in auth_client.get("/events").json()}
    # All four occurrences have started, so the last one takes it.
    assert _actuals(auth_client, ids["Past"], "2025-01-27T09:00:00Z") == {"energy": "5.00"}
    assert _actuals(auth_client, ids["Past"], "2025-01-06T09:00:00Z") == {}
    # None has started yet, so the first one takes it.
    assert _actuals(auth_client, ids["Future"], "2099-01-05T09:00:00Z") == {"energy": "7.00"}


def test_import_skips_a_row_with_a_negative_money_actual(auth_client) -> None:
    csv_text = HEADER_LINE + "\n" + _row(money_act="-1") + "\n"
    body = _upload(auth_client, csv_text).json()
    assert body["imported"] == 0
    assert body["skipped"] == 1
    assert auth_client.get("/events").json() == []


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
