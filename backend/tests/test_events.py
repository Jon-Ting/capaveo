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


def test_energy_estimate_within_scale_allowed(auth_client) -> None:
    # The fixed -5..+5 scale (D2): the bounds themselves are valid.
    for amount in ("-5", "5", "0", "2.5"):
        payload = {**EVENT, "costs": [{"resource_key": "energy", "estimated_amount": amount}]}
        assert auth_client.post("/events", json=payload).status_code == 201


def test_energy_estimate_out_of_scale_rejected(auth_client) -> None:
    for amount in ("-5.5", "6", "100"):
        payload = {**EVENT, "costs": [{"resource_key": "energy", "estimated_amount": amount}]}
        resp = auth_client.post("/events", json=payload)
        assert resp.status_code == 422
        assert "energy must be between" in resp.text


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


def test_update_keeps_fields_omitted_from_the_payload(auth_client) -> None:
    created = auth_client.post(
        "/events",
        json={
            **EVENT,
            "description": "Quarterly review",
            "tz": "Australia/Sydney",
            "all_day": False,
        },
    ).json()
    eid = created["id"]
    tag_id = auth_client.post("/tags", json={"name": "Work"}).json()["id"]
    auth_client.put(f"/events/{eid}", json={**EVENT, "tag_ids": [tag_id]})

    # A title-only update must not clear description, tz, costs or tags.
    resp = auth_client.put(f"/events/{eid}", json={"title": "Renamed"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "Renamed"
    assert body["description"] == "Quarterly review"
    assert body["tz"] == "Australia/Sydney"
    assert {c["resource_key"] for c in body["costs"]} == {"energy", "money"}
    assert [t["id"] for t in body["tags"]] == [tag_id]


def test_update_can_still_clear_description_explicitly(auth_client) -> None:
    eid = auth_client.post("/events", json={**EVENT, "description": "Notes"}).json()["id"]
    resp = auth_client.put(f"/events/{eid}", json={"description": None})
    assert resp.status_code == 200
    assert resp.json()["description"] is None


def test_update_keeps_custom_rrule_and_exdates_on_a_title_edit(auth_client) -> None:
    # "Every weekday" — a BYDAY rule the simple editor can't represent.
    rrule = "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"
    eid = auth_client.post("/events", json={**EVENT, "rrule": rrule}).json()["id"]
    # Cancel one occurrence so an EXDATE is stored.
    auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-01-05T09:00:00+00:00"},
    )

    resp = auth_client.put(f"/events/{eid}", json={"title": "Renamed"})
    assert resp.status_code == 200
    assert resp.json()["rrule"] == rrule

    # The cancelled occurrence is still skipped after the title-only edit.
    occ = auth_client.get(
        "/events/occurrences",
        params={"start": "2026-01-05T00:00:00+00:00", "end": "2026-01-10T00:00:00+00:00"},
    ).json()
    starts = [o["start_at"] for o in occ if o["event_id"] == eid]
    assert "2026-01-05T09:00:00Z" not in starts
    assert "2026-01-06T09:00:00Z" in starts


def test_update_still_replaces_fields_that_are_sent(auth_client) -> None:
    eid = auth_client.post(
        "/events", json={**EVENT, "tz": "Australia/Sydney", "description": "old"}
    ).json()["id"]
    resp = auth_client.put(
        f"/events/{eid}", json={"tz": "America/Chicago", "description": "new", "costs": []}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tz"] == "America/Chicago"
    assert body["description"] == "new"
    assert body["costs"] == []


RECURRING = {
    "title": "Weekly standup",
    "start_at": "2026-01-05T09:00:00+00:00",  # Monday
    "end_at": "2026-01-05T09:30:00+00:00",
    "rrule": "FREQ=WEEKLY",
}


def _occurrence_days(auth_client, eid: str, start: str, end: str) -> list[str]:
    occ = auth_client.get("/events/occurrences", params={"start": start, "end": end}).json()
    return [o["start_at"] for o in occ if o["event_id"] == eid]


def test_moving_a_series_start_shifts_its_cancelled_dates(auth_client) -> None:
    eid = auth_client.post("/events", json=RECURRING).json()["id"]
    # Cancel the 19 Jan occurrence.
    auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-01-19T09:00:00+00:00"},
    )
    # Move the whole series forward one day (Mon -> Tue).
    resp = auth_client.put(
        f"/events/{eid}",
        json={"start_at": "2026-01-06T09:00:00+00:00", "end_at": "2026-01-06T09:30:00+00:00"},
    )
    assert resp.status_code == 200

    days = _occurrence_days(
        auth_client, eid, "2026-01-01T00:00:00+00:00", "2026-01-31T00:00:00+00:00"
    )
    # The series is now Tuesdays, and the cancelled date moved with it (20 Jan gone, 13 kept).
    assert "2026-01-13T09:00:00Z" in days
    assert "2026-01-20T09:00:00Z" not in days
    # The old Monday cancellation isn't silently revived.
    assert "2026-01-19T09:00:00Z" not in days


def test_moving_a_series_start_shifts_its_actuals(auth_client) -> None:
    eid = auth_client.post("/events", json=RECURRING).json()["id"]
    # Log an actual on the 19 Jan occurrence.
    auth_client.put(
        f"/events/{eid}/actuals",
        json={
            "occurrence_start": "2026-01-19T09:00:00+00:00",
            "actuals": [{"resource_key": "energy", "actual_amount": "4"}],
        },
    )
    auth_client.put(
        f"/events/{eid}",
        json={"start_at": "2026-01-06T09:00:00+00:00", "end_at": "2026-01-06T09:30:00+00:00"},
    )
    # The actual now belongs to the 20 Jan occurrence, not the old 19 Jan slot.
    moved = auth_client.get(
        f"/events/{eid}/actuals", params={"occurrence_start": "2026-01-20T09:00:00+00:00"}
    )
    assert moved.status_code == 200
    assert moved.json()["actuals"] == [{"resource_key": "energy", "actual_amount": "4.00"}]
    # The old slot is no longer a live occurrence (Tuesdays now).
    assert (
        auth_client.get(
            f"/events/{eid}/actuals", params={"occurrence_start": "2026-01-19T09:00:00+00:00"}
        ).status_code
        == 422
    )


def test_changing_the_rule_asks_before_dropping_cancelled_dates(auth_client) -> None:
    eid = auth_client.post("/events", json=RECURRING).json()["id"]
    auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-01-19T09:00:00+00:00"},
    )
    # Switching weekly -> daily has no clean mapping; without confirmation it's a 409.
    resp = auth_client.put(f"/events/{eid}", json={"rrule": "FREQ=DAILY"})
    assert resp.status_code == 409
    assert "cancelled dates" in resp.text

    # The series is unchanged (still weekly, 19 Jan still cancelled).
    days = _occurrence_days(
        auth_client, eid, "2026-01-01T00:00:00+00:00", "2026-01-31T00:00:00+00:00"
    )
    assert days == ["2026-01-05T09:00:00Z", "2026-01-12T09:00:00Z", "2026-01-26T09:00:00Z"]


def test_changing_the_rule_with_confirmation_drops_cancelled_dates(auth_client) -> None:
    eid = auth_client.post("/events", json=RECURRING).json()["id"]
    auth_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-01-19T09:00:00+00:00"},
    )
    resp = auth_client.put(f"/events/{eid}?drop_series_edits=true", json={"rrule": "FREQ=DAILY"})
    assert resp.status_code == 200
    # Now daily with no cancellations.
    days = _occurrence_days(
        auth_client, eid, "2026-01-05T00:00:00+00:00", "2026-01-08T00:00:00+00:00"
    )
    assert days == ["2026-01-05T09:00:00Z", "2026-01-06T09:00:00Z", "2026-01-07T09:00:00Z"]


def test_changing_the_rule_without_cancelled_dates_needs_no_confirmation(auth_client) -> None:
    eid = auth_client.post("/events", json=RECURRING).json()["id"]
    resp = auth_client.put(f"/events/{eid}", json={"rrule": "FREQ=DAILY"})
    assert resp.status_code == 200
    assert resp.json()["rrule"] == "FREQ=DAILY"


def test_series_start_shift_is_timezone_aware(sydney_client) -> None:
    # A Sydney weekly 09:00 series.
    created = sydney_client.post(
        "/events",
        json={
            "title": "Standup",
            "start_at": "2026-09-27T23:00:00+00:00",  # Mon 28 Sep 09:00 AEST
            "end_at": "2026-09-27T23:30:00+00:00",
            "rrule": "FREQ=WEEKLY",
            "tz": "Australia/Sydney",
        },
    ).json()
    eid = created["id"]
    # Cancel the 12 Oct occurrence (post-DST): 11 Oct 22:00 UTC = Mon 12 Oct 09:00 AEDT.
    sydney_client.post(
        f"/events/{eid}/cancel-occurrence",
        json={"occurrence_start": "2026-10-11T22:00:00+00:00"},
    )
    # Move the series one day later (now Tuesdays), keeping 09:00 local.
    resp = sydney_client.put(
        f"/events/{eid}",
        json={"start_at": "2026-09-28T23:00:00+00:00", "end_at": "2026-09-28T23:30:00+00:00"},
    )
    assert resp.status_code == 200
    days = _occurrence_days(
        sydney_client, eid, "2026-09-27T00:00:00+00:00", "2026-10-31T00:00:00+00:00"
    )
    # The 13 Oct 09:00 AEDT occurrence (12 Oct 22:00 UTC) is cancelled; 6 Oct is kept.
    assert "2026-10-12T22:00:00Z" not in days
    assert "2026-10-05T22:00:00Z" in days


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
