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
    id="",
    title="Meeting",
    start="2026-01-05T09:00:00+00:00",
    end="2026-01-05T11:00:00+00:00",
    all_day="False",
    tz="UTC",
    rrule="",
    exdates="",
    duration="2.0",
    energy_est="3",
    energy_act="",
    money_est="40",
    money_act="",
    tags="",
):
    return ",".join(
        [
            id,
            title,
            "",
            start,
            end,
            all_day,
            tz,
            rrule,
            exdates,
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
        energy_act="4",
    )
    assert (
        _upload(auth_client, "\n".join([HEADER_LINE, past, future]) + "\n").json()["imported"] == 2
    )
    ids = {e["title"]: e["id"] for e in auth_client.get("/events").json()}
    # All four occurrences have started, so the last one takes it.
    assert _actuals(auth_client, ids["Past"], "2025-01-27T09:00:00Z") == {"energy": "5.00"}
    assert _actuals(auth_client, ids["Past"], "2025-01-06T09:00:00Z") == {}
    # None has started yet, so the first one takes it.
    assert _actuals(auth_client, ids["Future"], "2099-01-05T09:00:00Z") == {"energy": "4.00"}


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


def test_reimport_onto_same_account_is_idempotent(sydney_client) -> None:
    """Export then import back onto the same account: no duplicates, state unchanged."""
    tid = sydney_client.post(
        "/tags", json={"name": "Family", "kind": "people", "color": "#112233"}
    ).json()["id"]
    eid = sydney_client.post(
        "/events",
        json={
            "title": "Client meeting",
            "description": "notes",
            "start_at": "2026-01-05T09:00:00+11:00",
            "end_at": "2026-01-05T11:00:00+11:00",
            "rrule": "FREQ=WEEKLY",
            "costs": [{"resource_key": "energy", "estimated_amount": "3"}],
            "tag_ids": [tid],
        },
    ).json()["id"]
    sydney_client.post(
        f"/events/{eid}/cancel-occurrence", json={"occurrence_start": "2026-01-11T22:00:00Z"}
    )
    sydney_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "20", "tag_id": tid},
    )

    exported = sydney_client.get("/events/export.csv").text
    resp = _upload(sydney_client, exported)
    assert resp.status_code == 200
    assert resp.json()["imported"] == 1  # the one event, updated in place

    # Nothing duplicated.
    events = sydney_client.get("/events").json()
    assert len(events) == 1
    assert events[0]["id"] == eid  # same row, not a new one
    assert events[0]["description"] == "notes"
    tags = sydney_client.get("/tags").json()
    assert len([t for t in tags if t["name"] == "Family"]) == 1
    assert len(sydney_client.get("/budgets").json()) == 1

    # Re-importing a second time still changes nothing.
    assert _upload(sydney_client, exported).json()["imported"] == 1
    assert len(sydney_client.get("/events").json()) == 1
    assert len(sydney_client.get("/budgets").json()) == 1


def test_backup_round_trips_exdates_tags_and_budgets_to_clean_account(sydney_client) -> None:
    tid = sydney_client.post(
        "/tags",
        json={"name": "Boss", "kind": "people", "color": "#ff0000", "default_energy": "2"},
    ).json()["id"]
    eid = sydney_client.post(
        "/events",
        json={
            "title": "1:1",
            "start_at": "2026-01-05T09:00:00+11:00",
            "end_at": "2026-01-05T10:00:00+11:00",
            "rrule": "FREQ=WEEKLY",
            "tag_ids": [tid],
        },
    ).json()["id"]
    sydney_client.post(
        f"/events/{eid}/cancel-occurrence", json={"occurrence_start": "2026-01-11T22:00:00Z"}
    )
    sydney_client.post(
        "/budgets",
        json={"resource_key": "energy", "granularity": "week", "limit_amount": "15", "tag_id": tid},
    )
    exported = sydney_client.get("/events/export.csv").text

    from tests.conftest import register_and_login

    sydney_client.post("/auth/logout")
    sydney_client.cookies.clear()
    register_and_login(sydney_client, "clean@example.com", timezone="Australia/Sydney")
    assert _upload(sydney_client, exported).json()["skipped"] == 0

    # Tag came back with its metadata.
    boss = next(t for t in sydney_client.get("/tags").json() if t["name"] == "Boss")
    assert boss["kind"] == "people"
    assert boss["color"] == "#ff0000"
    assert boss["default_energy"] == "2.00"
    # The cancelled occurrence survives: that week has no occurrence.
    occ = sydney_client.get(
        "/events/occurrences",
        params={"start": "2026-01-10T00:00:00Z", "end": "2026-01-13T00:00:00Z"},
    ).json()
    assert occ == []
    # Budget came back, scoped to the recreated tag.
    budgets = sydney_client.get("/budgets").json()
    assert len(budgets) == 1
    assert budgets[0]["limit_amount"] == "15.00"
    assert budgets[0]["tag_id"] == boss["id"]


def test_import_budget_with_unknown_tag_is_skipped(auth_client) -> None:
    from app.services.csv_export import BUDGETS_MARKER

    csv_text = "\n".join(
        [
            HEADER_LINE,
            _row(title="x"),
            "",
            BUDGETS_MARKER,
            "resource_key,granularity,limit_amount,tag",
            "energy,week,10,Ghost",
        ]
    )
    body = _upload(auth_client, csv_text).json()
    assert body["imported"] == 1  # the event
    assert any("unknown tag" in e["reason"].lower() for e in body["errors"])
    assert auth_client.get("/budgets").json() == []


def test_import_keeps_existing_tag_metadata(auth_client) -> None:
    """A tag the user already tuned is not overwritten by the backup's version."""
    from app.services.csv_export import TAGS_MARKER

    auth_client.post("/tags", json={"name": "Work", "color": "#010203", "kind": "general"})
    csv_text = "\n".join(
        [
            HEADER_LINE,
            "",
            TAGS_MARKER,
            "name,color,kind,default_energy,default_money",
            "Work,#999999,people,,",
        ]
    )
    assert _upload(auth_client, csv_text).status_code == 200
    work = next(t for t in auth_client.get("/tags").json() if t["name"] == "Work")
    assert work["color"] == "#010203"  # unchanged
    assert work["kind"] == "general"
