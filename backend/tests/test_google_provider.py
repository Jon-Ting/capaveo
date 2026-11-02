"""Google provider tests via httpx MockTransport. No real network or credentials."""

import base64
import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.services.providers.base import ExternalEvent, NotOrganizerError, ProviderError
from app.services.providers.google import (
    GoogleCalendarProvider,
    _parse_event,
    _parse_recurrence,
    _to_google,
)


def _id_token(email: str) -> str:
    """Build an unsigned id_token whose payload carries an email claim."""
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    payload = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return f"{header}.{payload}.sig"


def _provider(handler) -> GoogleCalendarProvider:
    """A provider whose httpx client is backed by a route handler."""
    transport = httpx.MockTransport(handler)
    return GoogleCalendarProvider(client=httpx.Client(transport=transport))


# --- OAuth -----------------------------------------------------------------


def test_build_authorization_url_carries_state() -> None:
    url = _provider(lambda r: httpx.Response(200)).build_authorization_url(state="abc123")
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "state=abc123" in url
    assert "access_type=offline" in url


def test_exchange_code_returns_refresh_token_and_account() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "oauth2.googleapis.com"
        return httpx.Response(
            200,
            json={
                "refresh_token": "1//refresh-abc",
                "access_token": "ya29.access",
                "id_token": _id_token("user@gmail.com"),
            },
        )

    result = _provider(handler).exchange_code(code="auth-code")
    assert result.refresh_token == "1//refresh-abc"
    assert result.external_account == "user@gmail.com"


def test_exchange_code_without_refresh_token_raises() -> None:
    handler = lambda r: httpx.Response(200, json={"access_token": "ya29.x"})  # noqa: E731
    with pytest.raises(ProviderError, match="refresh token"):
        _provider(handler).exchange_code(code="auth-code")


def test_non_google_host_refused() -> None:
    # Even if a URL slipped through, the host guard blocks it. Exercised by
    # pointing delete at a crafted uid containing a host is not possible here, so
    # we assert the guard directly.
    from app.services.providers.google import GoogleCalendarProvider as G

    with pytest.raises(ProviderError, match="non-Google host"):
        G._check_host("https://evil.example.com/steal")


# --- list_changes ----------------------------------------------------------


def test_list_changes_incremental_returns_events_and_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        assert request.url.params.get("syncToken") == "prev-token"
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "evt-1",
                        "summary": "Standup",
                        "status": "confirmed",
                        "start": {"dateTime": "2026-10-01T09:00:00+00:00", "timeZone": "UTC"},
                        "end": {"dateTime": "2026-10-01T09:30:00+00:00", "timeZone": "UTC"},
                        "updated": "2026-09-20T12:00:00Z",
                    }
                ],
                "nextSyncToken": "new-token",
            },
        )

    cs = _provider(handler).list_changes(
        refresh_token="r", calendar_id="primary", sync_token="prev-token"
    )
    assert cs.next_sync_token == "new-token"
    assert len(cs.events) == 1
    assert cs.events[0].external_uid == "evt-1"
    assert cs.events[0].title == "Standup"
    assert cs.events[0].deleted is False


def test_list_changes_paginates() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        if calls["n"] == 0:
            calls["n"] += 1
            return httpx.Response(
                200,
                json={
                    "items": [_min_item("a")],
                    "nextPageToken": "page-2",
                },
            )
        return httpx.Response(200, json={"items": [_min_item("b")], "nextSyncToken": "tok"})

    cs = _provider(handler).list_changes(refresh_token="r", calendar_id="primary", sync_token=None)
    assert {e.external_uid for e in cs.events} == {"a", "b"}
    assert cs.next_sync_token == "tok"


def test_list_changes_410_falls_back_to_window() -> None:
    seen = {"sync_token_seen": False, "window_seen": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        if request.url.params.get("syncToken") == "stale":
            seen["sync_token_seen"] = True
            return httpx.Response(410, json={"error": "gone"})
        # Fallback: no syncToken, a bounded timeMin instead.
        seen["window_seen"] = True
        assert "timeMin" in request.url.params
        return httpx.Response(200, json={"items": [_min_item("fresh")], "nextSyncToken": "t2"})

    cs = _provider(handler).list_changes(
        refresh_token="r", calendar_id="primary", sync_token="stale"
    )
    assert seen["sync_token_seen"] and seen["window_seen"]
    assert [e.external_uid for e in cs.events] == ["fresh"]
    assert cs.next_sync_token == "t2"


def test_list_changes_error_without_token_propagates() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(ProviderError, match="500"):
        _provider(handler).list_changes(refresh_token="r", calendar_id="primary", sync_token=None)


def test_cancelled_event_marked_deleted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        return httpx.Response(
            200,
            json={
                "items": [{"id": "gone-1", "status": "cancelled"}],
                "nextSyncToken": "t",
            },
        )

    cs = _provider(handler).list_changes(refresh_token="r", calendar_id="primary", sync_token="s")
    assert cs.events[0].deleted is True


# --- upsert / delete -------------------------------------------------------


def test_upsert_create_posts_and_returns_id() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        assert request.method == "POST"
        assert json.loads(request.content)["summary"] == "New"
        return httpx.Response(200, json={"id": "created-1"})

    ext_id = _provider(handler).upsert_event(
        refresh_token="r", calendar_id="primary", external_uid=None, event=_ext("New")
    )
    assert ext_id == "created-1"


def test_upsert_update_patches_only_capaveo_fields() -> None:
    """An update GETs the event (to check ownership) then PATCHes managed fields only.

    A PATCH is a merge, so Google keeps attendees/location/conferencing/reminders;
    the body must carry only what Capaveo owns and must not be a whole-resource PUT.
    """
    seen = {"get": False, "patch_body": None}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        if request.method == "GET":
            seen["get"] = True
            assert request.url.path.endswith("/events/existing-1")
            return httpx.Response(200, json={"id": "existing-1", "organizer": {"self": True}})
        assert request.method == "PATCH"
        assert request.url.path.endswith("/events/existing-1")
        seen["patch_body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "existing-1"})

    ext_id = _provider(handler).upsert_event(
        refresh_token="r",
        calendar_id="primary",
        external_uid="existing-1",
        event=_ext("Upd", description="notes"),
    )
    assert ext_id == "existing-1"
    assert seen["get"] is True
    body = seen["patch_body"]
    # Exactly the Capaveo-managed fields — nothing that would clear Google's own data.
    assert set(body) == {"summary", "description", "start", "end"}
    assert body["summary"] == "Upd"
    assert body["description"] == "notes"


def test_upsert_update_patch_includes_recurrence_when_present() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        if request.method == "GET":
            return httpx.Response(200, json={"id": "r1", "organizer": {"self": True}})
        assert request.method == "PATCH"
        body = json.loads(request.content)
        assert body["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO"]
        return httpx.Response(200, json={"id": "r1"})

    _provider(handler).upsert_event(
        refresh_token="r",
        calendar_id="primary",
        external_uid="r1",
        event=_ext("Weekly", rrule="FREQ=WEEKLY;BYDAY=MO"),
    )


def test_upsert_update_skips_when_not_organizer() -> None:
    """An event the user doesn't organize is skipped (no PATCH) via NotOrganizerError."""
    seen = {"patched": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        if request.method == "GET":
            return httpx.Response(200, json={"id": "shared-1", "organizer": {"self": False}})
        seen["patched"] = True  # should never be reached
        return httpx.Response(200, json={"id": "shared-1"})

    with pytest.raises(NotOrganizerError, match="not the organizer"):
        _provider(handler).upsert_event(
            refresh_token="r", calendar_id="primary", external_uid="shared-1", event=_ext("Upd")
        )
    assert seen["patched"] is False


def test_upsert_update_skips_when_organizer_node_missing() -> None:
    """A malformed/absent organizer node defaults to not-organizer (fail safe)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        if request.method == "GET":
            return httpx.Response(200, json={"id": "x"})  # no organizer node
        return httpx.Response(200, json={"id": "x"})

    with pytest.raises(NotOrganizerError):
        _provider(handler).upsert_event(
            refresh_token="r", calendar_id="primary", external_uid="x", event=_ext("Upd")
        )


def test_upsert_update_skips_when_event_gone() -> None:
    """A 404 on the pre-PATCH GET is a skip, not a hard failure."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        return httpx.Response(404, json={"error": "not found"})

    with pytest.raises(NotOrganizerError, match="no longer exists"):
        _provider(handler).upsert_event(
            refresh_token="r", calendar_id="primary", external_uid="gone", event=_ext("Upd")
        )


def test_delete_swallows_already_gone() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        return httpx.Response(410, json={"error": "gone"})

    # Should not raise: deleting an already-deleted event is a no-op.
    _provider(handler).delete_event(refresh_token="r", calendar_id="primary", external_uid="x")


# --- recurrence mapping ----------------------------------------------------


def test_parse_recurrence_extracts_rrule_and_utc_exdates() -> None:
    """A UTC (…Z or TZID=UTC) EXDATE is stored as a UTC ISO instant."""
    rrule, exdates = _parse_recurrence(
        ["RRULE:FREQ=WEEKLY;BYDAY=MO", "EXDATE;TZID=UTC:20261005T090000,20261012T090000"]
    )
    assert rrule == "FREQ=WEEKLY;BYDAY=MO"
    assert exdates == "2026-10-05T09:00:00+00:00,2026-10-12T09:00:00+00:00"


def test_parse_recurrence_resolves_tzid_exdate_in_its_zone() -> None:
    """A TZID EXDATE is read in its zone, not as UTC (the core 2.3 inbound fix)."""
    _, exdates = _parse_recurrence(["EXDATE;TZID=Australia/Sydney:20261109T090000"])
    # Sydney 09:00 on 9 Nov 2026 (AEDT, +11) is 22:00 on 8 Nov UTC.
    assert exdates == "2026-11-08T22:00:00+00:00"


def test_parse_recurrence_handles_zulu_exdate() -> None:
    _, exdates = _parse_recurrence(["EXDATE:20261109T090000Z"])
    assert exdates == "2026-11-09T09:00:00+00:00"


def test_parse_recurrence_none() -> None:
    assert _parse_recurrence(None) == (None, None)


def test_recurrence_round_trips_through_google_payload() -> None:
    """Stored UTC-ISO EXDATEs emit as RFC 5545 basic UTC (…Z) and parse back."""
    ev = _ext("Weekly", rrule="FREQ=WEEKLY;BYDAY=MO", exdates="2026-10-05T09:00:00+00:00")
    payload = _to_google(ev)
    assert payload["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO", "EXDATE:20261005T090000Z"]
    # And parsing a Google item with those lines recovers the same UTC instant.
    item = {
        "id": "r1",
        "summary": "Weekly",
        "status": "confirmed",
        "start": {"dateTime": "2026-10-05T09:00:00+00:00", "timeZone": "UTC"},
        "end": {"dateTime": "2026-10-05T10:00:00+00:00", "timeZone": "UTC"},
        "recurrence": payload["recurrence"],
        "updated": "2026-09-01T00:00:00Z",
    }
    parsed = _parse_event(item)
    assert parsed.rrule == "FREQ=WEEKLY;BYDAY=MO"
    assert parsed.exdates == "2026-10-05T09:00:00+00:00"


# --- single-occurrence overrides -------------------------------------------


def test_parse_cancelled_occurrence_carries_series_and_original_start() -> None:
    """A cancelled instance keeps its recurringEventId and originalStartTime."""
    item = {
        "id": "series_20261109T090000",
        "status": "cancelled",
        "recurringEventId": "series-1",
        "originalStartTime": {
            "dateTime": "2026-11-09T09:00:00+11:00",
            "timeZone": "Australia/Sydney",
        },
        "updated": "2026-11-01T00:00:00Z",
    }
    parsed = _parse_event(item)
    assert parsed.deleted is True
    assert parsed.recurring_event_uid == "series-1"
    # Sydney 09:00 (AEDT) is 22:00 UTC the previous day.
    assert parsed.original_start == datetime(2026, 11, 8, 22, 0, tzinfo=UTC)


def test_parse_moved_occurrence_carries_series_original_and_new_start() -> None:
    """A moved instance is confirmed, with the series, the old slot and its new time."""
    item = {
        "id": "series_20261109T090000",
        "status": "confirmed",
        "summary": "Standup (moved)",
        "recurringEventId": "series-1",
        "originalStartTime": {
            "dateTime": "2026-11-09T09:00:00+11:00",
            "timeZone": "Australia/Sydney",
        },
        "start": {"dateTime": "2026-11-09T14:00:00+11:00", "timeZone": "Australia/Sydney"},
        "end": {"dateTime": "2026-11-09T15:00:00+11:00", "timeZone": "Australia/Sydney"},
        "updated": "2026-11-01T00:00:00Z",
    }
    parsed = _parse_event(item)
    assert parsed.deleted is False
    assert parsed.recurring_event_uid == "series-1"
    assert parsed.original_start == datetime(2026, 11, 8, 22, 0, tzinfo=UTC)
    assert parsed.start_at == datetime(2026, 11, 9, 3, 0, tzinfo=UTC)  # 14:00 AEDT
    assert parsed.tz == "Australia/Sydney"


def test_parse_ordinary_event_has_no_override_fields() -> None:
    parsed = _parse_event(_min_item("plain"))
    assert parsed.recurring_event_uid is None
    assert parsed.original_start is None


# --- declined events -------------------------------------------------------


def _attendee_item(response_status: str, *, is_self: bool = True) -> dict:
    """A confirmed timed item carrying one attendee (the user) with a given status."""
    item = _min_item("evt-att")
    item["attendees"] = [{"responseStatus": response_status, "self": is_self}]
    return item


def test_declined_event_is_marked_deleted() -> None:
    """A declined event is treated like a cancelled one so it isn't imported."""
    parsed = _parse_event(_attendee_item("declined"))
    assert parsed.deleted is True


@pytest.mark.parametrize("status", ["accepted", "needsAction", "tentative"])
def test_non_declined_response_is_not_deleted(status: str) -> None:
    parsed = _parse_event(_attendee_item(status))
    assert parsed.deleted is False


def test_event_without_attendees_is_not_declined() -> None:
    """A personal event (no attendees) is never read as declined."""
    parsed = _parse_event(_min_item("solo"))
    assert parsed.deleted is False


def test_only_the_users_own_declined_response_counts() -> None:
    """Someone else declining doesn't remove the event; only the self entry matters."""
    item = _min_item("shared")
    item["attendees"] = [
        {"responseStatus": "declined", "self": False},
        {"responseStatus": "accepted", "self": True},
    ]
    assert _parse_event(item).deleted is False


def test_malformed_attendees_default_to_not_declined() -> None:
    """Untrusted/odd shapes fall back to not-declined (fail safe)."""
    item = _min_item("odd")
    item["attendees"] = "not-a-list"
    assert _parse_event(item).deleted is False


def test_declined_instance_override_keeps_series_fields_and_is_deleted() -> None:
    """A declined occurrence override flows through the cancelled-occurrence path."""
    item = {
        "id": "series_20261109T090000",
        "status": "confirmed",
        "recurringEventId": "series-1",
        "originalStartTime": {
            "dateTime": "2026-11-09T09:00:00+11:00",
            "timeZone": "Australia/Sydney",
        },
        "attendees": [{"responseStatus": "declined", "self": True}],
        "updated": "2026-11-01T00:00:00Z",
    }
    parsed = _parse_event(item)
    assert parsed.deleted is True
    assert parsed.recurring_event_uid == "series-1"
    assert parsed.original_start == datetime(2026, 11, 8, 22, 0, tzinfo=UTC)


def test_free_transparent_event_is_imported_unchanged() -> None:
    """A "free" (transparent) event still counts: transparency doesn't filter it."""
    item = _min_item("free-1")
    item["transparency"] = "transparent"
    parsed = _parse_event(item)
    assert parsed.deleted is False
    assert parsed.title == "free-1"


def test_all_day_event_uses_date_fields() -> None:
    ev = _ext("Holiday", all_day=True)
    payload = _to_google(ev)
    assert "date" in payload["start"]
    assert "dateTime" not in payload["start"]


def test_all_day_event_anchors_to_local_midnight_in_its_zone() -> None:
    """A date-only Google event is read as midnight in its zone, not UTC midnight.

    East of UTC, UTC midnight reads as mid-morning on the stored day; parsing the
    date at local midnight keeps the right calendar day in the user's zone.
    """
    item = {
        "id": "leave-1",
        "summary": "Leave",
        "status": "confirmed",
        # Google sends a bare date and the calendar's zone for all-day events.
        "start": {"date": "2026-12-21", "timeZone": "Australia/Sydney"},
        "end": {"date": "2026-12-24", "timeZone": "Australia/Sydney"},
        "updated": "2026-12-01T00:00:00Z",
    }
    parsed = _parse_event(item)
    assert parsed.all_day is True
    assert parsed.tz == "Australia/Sydney"
    sydney = ZoneInfo("Australia/Sydney")
    # Both ends land on local midnight of the intended calendar date.
    assert parsed.start_at.astimezone(sydney) == datetime(2026, 12, 21, tzinfo=sydney)
    assert parsed.end_at.astimezone(sydney) == datetime(2026, 12, 24, tzinfo=sydney)
    # Stored as a UTC instant, Sydney's 21 Dec midnight is the 20th in UTC.
    assert parsed.start_at == datetime(2026, 12, 20, 13, 0, tzinfo=UTC)


def test_all_day_event_without_zone_defaults_to_utc_midnight() -> None:
    """A date-only node with no zone falls back to UTC midnight (unchanged behaviour)."""
    item = {
        "id": "leave-2",
        "summary": "Leave",
        "status": "confirmed",
        "start": {"date": "2026-12-21"},
        "end": {"date": "2026-12-22"},
        "updated": "2026-12-01T00:00:00Z",
    }
    parsed = _parse_event(item)
    assert parsed.all_day is True
    assert parsed.start_at == datetime(2026, 12, 21, tzinfo=UTC)


def test_all_day_round_trips_through_google_payload_in_a_non_utc_zone() -> None:
    """Parsing then re-emitting an all-day event preserves its calendar date."""
    item = {
        "id": "leave-3",
        "summary": "Leave",
        "status": "confirmed",
        "start": {"date": "2026-12-21", "timeZone": "Australia/Sydney"},
        "end": {"date": "2026-12-24", "timeZone": "Australia/Sydney"},
        "updated": "2026-12-01T00:00:00Z",
    }
    parsed = _parse_event(item)
    payload = _to_google(parsed)
    assert payload["start"]["date"] == "2026-12-21"
    assert payload["end"]["date"] == "2026-12-24"


# --- helpers ---------------------------------------------------------------


def _min_item(uid: str) -> dict:
    return {
        "id": uid,
        "summary": uid,
        "status": "confirmed",
        "start": {"dateTime": "2026-10-01T09:00:00+00:00", "timeZone": "UTC"},
        "end": {"dateTime": "2026-10-01T10:00:00+00:00", "timeZone": "UTC"},
        "updated": "2026-09-20T12:00:00Z",
    }


def _ext(
    title: str, *, all_day: bool = False, rrule=None, exdates=None, description=None
) -> ExternalEvent:
    return ExternalEvent(
        external_uid="local",
        title=title,
        description=description,
        start_at=datetime(2026, 10, 5, 9, 0, tzinfo=UTC),
        end_at=datetime(2026, 10, 5, 10, 0, tzinfo=UTC),
        all_day=all_day,
        tz="UTC",
        rrule=rrule,
        exdates=exdates,
        updated_at=None,
    )
