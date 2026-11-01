"""Google Calendar provider: OAuth2 + Calendar API v3 over httpx.

Access tokens are fetched on demand from the stored refresh token and never
persisted or logged. All egress goes to an allowlist of Google hosts with TLS
verification always on.
"""

import logging
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import urlencode

import httpx

from app.config import settings
from app.services.providers.base import (
    ChangeSet,
    ExternalEvent,
    OAuthResult,
    ProviderError,
    TokenRevokedError,
)
from app.services.recurrence import as_utc
from app.services.timezones import zone_info

logger = logging.getLogger(__name__)

_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_API_BASE = "https://www.googleapis.com/calendar/v3"
_SCOPES = "https://www.googleapis.com/auth/calendar.events"

# Only these hosts may be contacted (SSRF / egress guard).
_ALLOWED_HOSTS = frozenset({"accounts.google.com", "oauth2.googleapis.com", "www.googleapis.com"})

# Bounded window for a full re-fetch when the incremental sync token is stale.
_FALLBACK_WINDOW_DAYS = 400
_HTTP_GONE = 410


class GoogleCalendarProvider:
    """Implements the CalendarProvider protocol for Google Calendar."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        # Tests inject an httpx.Client backed by a MockTransport; prod builds one
        # with TLS verification on (httpx default) and a sane timeout.
        self._client = client or httpx.Client(timeout=30.0)

    # --- OAuth ---------------------------------------------------------------

    def build_authorization_url(self, *, state: str) -> str:
        """Return the Google consent URL carrying the CSRF state parameter."""
        params = {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": _SCOPES,
            "access_type": "offline",  # request a refresh token
            "prompt": "consent",
            "state": state,
        }
        return f"{_AUTH_URL}?{urlencode(params)}"

    def exchange_code(self, *, code: str) -> OAuthResult:
        """Exchange an auth code for a refresh token and the account email."""
        data = {
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_redirect_uri,
            "grant_type": "authorization_code",
        }
        payload = self._post_form(_TOKEN_URL, data)
        refresh_token = payload.get("refresh_token")
        if not refresh_token:
            # No refresh token means we can't sync later; surface clearly.
            raise ProviderError("Google did not return a refresh token")
        account = self._account_from_id_token(payload.get("id_token"))
        return OAuthResult(refresh_token=refresh_token, external_account=account)

    def _access_token(self, refresh_token: str) -> str:
        """Exchange a stored refresh token for a short-lived access token."""
        data = {
            "refresh_token": refresh_token,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "grant_type": "refresh_token",
        }
        payload = self._post_form(_TOKEN_URL, data)
        token = payload.get("access_token")
        if not token:
            raise ProviderError("Google did not return an access token")
        return token

    # --- Calendar API --------------------------------------------------------

    def list_changes(
        self, *, refresh_token: str, calendar_id: str, sync_token: str | None
    ) -> ChangeSet:
        """List changed events incrementally; on a stale token, window-fetch fresh."""
        access = self._access_token(refresh_token)
        try:
            return self._list_events(access, calendar_id, sync_token=sync_token)
        except ProviderError as exc:
            if sync_token is not None and exc.status == _HTTP_GONE:
                # Stale sync token: reset and do a bounded full fetch.
                logger.info("Google sync token stale; falling back to windowed fetch")
                return self._list_events(access, calendar_id, sync_token=None)
            raise

    def _list_events(self, access: str, calendar_id: str, *, sync_token: str | None) -> ChangeSet:
        url = f"{_API_BASE}/calendars/{calendar_id}/events"
        events: list[ExternalEvent] = []
        page_token: str | None = None
        next_sync_token: str | None = None
        while True:
            params: dict[str, str] = {"showDeleted": "true", "singleEvents": "false"}
            if sync_token:
                params["syncToken"] = sync_token
            else:
                # Bounded window keeps a first/reset sync from pulling all history.
                floor = datetime.now(UTC) - timedelta(days=_FALLBACK_WINDOW_DAYS)
                params["timeMin"] = floor.isoformat()
            if page_token:
                params["pageToken"] = page_token
            body = self._get(url, access, params)
            for item in body.get("items", []):
                events.append(_parse_event(item))
            next_sync_token = body.get("nextSyncToken") or next_sync_token
            page_token = body.get("nextPageToken")
            if not page_token:
                break
        return ChangeSet(events=events, next_sync_token=next_sync_token)

    def upsert_event(
        self,
        *,
        refresh_token: str,
        calendar_id: str,
        external_uid: str | None,
        event: ExternalEvent,
    ) -> str:
        """Create (POST) or update (PUT) an external event; return its id."""
        access = self._access_token(refresh_token)
        payload = _to_google(event)
        base = f"{_API_BASE}/calendars/{calendar_id}/events"
        if external_uid:
            body = self._request("PUT", f"{base}/{external_uid}", access, json=payload)
        else:
            body = self._request("POST", base, access, json=payload)
        new_id = body.get("id")
        if not new_id:
            raise ProviderError("Google did not return an event id")
        return new_id

    def delete_event(self, *, refresh_token: str, calendar_id: str, external_uid: str) -> None:
        """Delete an external event (idempotent: a 410/404 is treated as gone)."""
        access = self._access_token(refresh_token)
        url = f"{_API_BASE}/calendars/{calendar_id}/events/{external_uid}"
        try:
            self._request("DELETE", url, access)
        except ProviderError as exc:
            if exc.status in (404, _HTTP_GONE):
                return  # already gone
            raise

    # --- HTTP plumbing -------------------------------------------------------

    def _get(self, url: str, access: str, params: dict[str, str]) -> dict:
        return self._request("GET", url, access, params=params)

    def _post_form(self, url: str, data: dict[str, str]) -> dict:
        self._check_host(url)
        resp = self._client.post(url, data=data)
        # A revoked/expired refresh token surfaces as OAuth "invalid_grant". Treat
        # it as unrecoverable so the caller can flag the connection for reconnect.
        if not resp.is_success and self._is_invalid_grant(resp):
            raise TokenRevokedError("Google credential is no longer valid", status=resp.status_code)
        return self._json_or_raise(resp)

    @staticmethod
    def _is_invalid_grant(resp: httpx.Response) -> bool:
        """True when a token-endpoint error is Google's revoked/expired-grant signal."""
        try:
            return resp.json().get("error") == "invalid_grant"
        except ValueError:
            return False

    def _request(
        self,
        method: str,
        url: str,
        access: str,
        *,
        params: dict[str, str] | None = None,
        json: dict | None = None,
    ) -> dict:
        self._check_host(url)
        headers = {"Authorization": f"Bearer {access}"}
        resp = self._client.request(method, url, params=params, json=json, headers=headers)
        if method == "DELETE" and resp.status_code in (200, 204):
            return {}
        return self._json_or_raise(resp)

    @staticmethod
    def _check_host(url: str) -> None:
        host = httpx.URL(url).host
        if host not in _ALLOWED_HOSTS:
            raise ProviderError(f"Refusing to contact non-Google host: {host}")

    @staticmethod
    def _json_or_raise(resp: httpx.Response) -> dict:
        if resp.is_success:
            if not resp.content:
                return {}
            return resp.json()
        # Never include tokens or request bodies in the error.
        raise ProviderError(f"Google API error {resp.status_code}", status=resp.status_code)

    @staticmethod
    def _account_from_id_token(id_token: str | None) -> str:
        """Extract the account email from an OIDC id_token without verifying sig.

        The id_token here comes straight from Google's token endpoint over TLS, so
        it is trusted for identifying the account; we only need the email claim.
        """
        if not id_token:
            return "unknown"
        import base64
        import json

        try:
            payload_b64 = id_token.split(".")[1]
            padded = payload_b64 + "=" * (-len(payload_b64) % 4)
            claims = json.loads(base64.urlsafe_b64decode(padded))
            return claims.get("email") or claims.get("sub") or "unknown"
        except (ValueError, IndexError, KeyError):
            return "unknown"


# --- Event mapping (module-level, easily unit-tested) ----------------------


def _parse_event(item: dict) -> ExternalEvent:
    """Map a Google event resource into the normalized ExternalEvent."""
    deleted = item.get("status") == "cancelled"
    if deleted:
        # A cancelled item carries only id (+ maybe updated); no start/end to parse.
        updated = item.get("updated")
        epoch = datetime.fromtimestamp(0, UTC)
        return ExternalEvent(
            external_uid=item["id"],
            title="",
            description=None,
            start_at=epoch,
            end_at=epoch,
            all_day=False,
            tz="UTC",
            rrule=None,
            exdates=None,
            updated_at=as_utc(datetime.fromisoformat(updated)) if updated else None,
            deleted=True,
        )
    start_raw = item.get("start", {})
    end_raw = item.get("end", {})
    all_day = "date" in start_raw
    tz = start_raw.get("timeZone") or "UTC"
    # An all-day node is a bare calendar date with no zone; anchor it to local
    # midnight in the event's zone so it lands on the right day (a UTC midnight
    # would read as mid-morning, and the wrong day, east of UTC).
    start_at = _parse_dt(start_raw, tz)
    end_at = _parse_dt(end_raw, tz)
    rrule, exdates = _parse_recurrence(item.get("recurrence"))
    updated = item.get("updated")
    return ExternalEvent(
        external_uid=item["id"],
        title=item.get("summary") or "(no title)",
        description=item.get("description"),
        start_at=start_at,
        end_at=end_at,
        all_day=all_day,
        tz=tz,
        rrule=rrule,
        exdates=exdates,
        updated_at=as_utc(datetime.fromisoformat(updated)) if updated else None,
        deleted=deleted,
    )


def _parse_dt(node: dict, tz: str = "UTC") -> datetime:
    """Parse a Google start/end node (dateTime for timed, date for all-day).

    A date-only (all-day) value is read as local midnight in `tz` and returned as a
    UTC instant, so its local date is preserved rather than shifted by the offset.
    """
    if "dateTime" in node:
        return as_utc(datetime.fromisoformat(node["dateTime"]))
    if "date" in node:
        day = date.fromisoformat(node["date"])
        return datetime.combine(day, time(), tzinfo=zone_info(tz)).astimezone(UTC)
    raise ProviderError("Google event start/end missing dateTime and date")


def _parse_recurrence(lines: list[str] | None) -> tuple[str | None, str | None]:
    """Split Google's recurrence[] lines into a single RRULE + EXDATE string."""
    if not lines:
        return None, None
    rrule: str | None = None
    exdate_parts: list[str] = []
    for line in lines:
        if line.startswith("RRULE:"):
            rrule = line[len("RRULE:") :]
        elif line.startswith("EXDATE"):
            # EXDATE may carry params (EXDATE;TZID=...:...); keep the value after ':'.
            _, _, value = line.partition(":")
            exdate_parts.extend(p for p in value.split(",") if p)
    exdates = ",".join(exdate_parts) if exdate_parts else None
    return rrule, exdates


def _to_google(event: ExternalEvent) -> dict:
    """Map a normalized ExternalEvent into a Google event resource for write."""
    payload: dict = {
        "summary": event.title,
        "description": event.description,
    }
    if event.all_day:
        # The stored instants are local midnight in the event's zone; emit the
        # local calendar date, not the UTC date, so the day survives the round trip.
        zone = zone_info(event.tz)
        payload["start"] = {"date": as_utc(event.start_at).astimezone(zone).date().isoformat()}
        payload["end"] = {"date": as_utc(event.end_at).astimezone(zone).date().isoformat()}
    else:
        payload["start"] = {"dateTime": event.start_at.isoformat(), "timeZone": event.tz}
        payload["end"] = {"dateTime": event.end_at.isoformat(), "timeZone": event.tz}
    recurrence: list[str] = []
    if event.rrule:
        recurrence.append(f"RRULE:{event.rrule}")
    if event.exdates:
        recurrence.append(f"EXDATE:{event.exdates}")
    if recurrence:
        payload["recurrence"] = recurrence
    return payload
