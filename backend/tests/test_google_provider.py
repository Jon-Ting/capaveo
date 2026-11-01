"""Google provider tests via httpx MockTransport. No real network or credentials."""

import base64
import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.services.providers.base import ExternalEvent, ProviderError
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


def test_upsert_update_puts_to_existing_id() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        assert request.method == "PUT"
        assert request.url.path.endswith("/events/existing-1")
        return httpx.Response(200, json={"id": "existing-1"})

    ext_id = _provider(handler).upsert_event(
        refresh_token="r", calendar_id="primary", external_uid="existing-1", event=_ext("Upd")
    )
    assert ext_id == "existing-1"


def test_delete_swallows_already_gone() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "ya29.access"})
        return httpx.Response(410, json={"error": "gone"})

    # Should not raise: deleting an already-deleted event is a no-op.
    _provider(handler).delete_event(refresh_token="r", calendar_id="primary", external_uid="x")


# --- recurrence mapping ----------------------------------------------------


def test_parse_recurrence_extracts_rrule_and_exdates() -> None:
    rrule, exdates = _parse_recurrence(
        ["RRULE:FREQ=WEEKLY;BYDAY=MO", "EXDATE;TZID=UTC:20261005T090000,20261012T090000"]
    )
    assert rrule == "FREQ=WEEKLY;BYDAY=MO"
    assert exdates == "20261005T090000,20261012T090000"


def test_parse_recurrence_none() -> None:
    assert _parse_recurrence(None) == (None, None)


def test_recurrence_round_trips_through_google_payload() -> None:
    ev = _ext("Weekly", rrule="FREQ=WEEKLY;BYDAY=MO", exdates="20261005T090000")
    payload = _to_google(ev)
    assert payload["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO", "EXDATE:20261005T090000"]
    # And parsing a Google item with those lines recovers the same values.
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
    assert parsed.exdates == "20261005T090000"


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


def _ext(title: str, *, all_day: bool = False, rrule=None, exdates=None) -> ExternalEvent:
    return ExternalEvent(
        external_uid="local",
        title=title,
        description=None,
        start_at=datetime(2026, 10, 5, 9, 0, tzinfo=UTC),
        end_at=datetime(2026, 10, 5, 10, 0, tzinfo=UTC),
        all_day=all_day,
        tz="UTC",
        rrule=rrule,
        exdates=exdates,
        updated_at=None,
    )
