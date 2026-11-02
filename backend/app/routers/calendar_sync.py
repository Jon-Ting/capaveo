"""Calendar-sync routes: connect/disconnect a Google account, list connections.

All endpoints are scoped to the authenticated user. OAuth refresh tokens are
encrypted before storage and never returned. The manual sync trigger arrives in
a later slice.
"""

import logging
import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.config import settings
from app.db import get_db
from app.models.calendar_connection import CalendarConnection
from app.models.user import User
from app.repositories.calendar import (
    find_connection_by_account,
    get_connection,
    list_connections,
)
from app.schemas.calendar_sync import (
    ConnectionOut,
    ConnectStartIn,
    ConnectStartOut,
    DirectionSummary,
    OAuthCallbackIn,
    SyncConfigOut,
    SyncErrorItem,
    SyncSummaryOut,
)
from app.services.crypto import encrypt_token
from app.services.oauth_state import OAuthStateError, issue_state, verify_state
from app.services.providers.base import ProviderError
from app.services.providers.google import GoogleCalendarProvider
from app.services.rate_limit import sync_rate_limit
from app.services.sync import (
    DirectionResult,
    ReconnectRequiredError,
    SyncError,
    SyncSummary,
    remove_connection_and_imports,
    soft_disconnect,
    sync_connection,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sync", tags=["sync"])

_PROVIDER = "google"
# The single calendar synced per connection in this slice.
_DEFAULT_CALENDAR_ID = "primary"


def get_google_provider() -> GoogleCalendarProvider:
    """Provider factory; overridden in tests to inject a fake (no network)."""
    return GoogleCalendarProvider()


def _dashboard_redirect(**params: str) -> RedirectResponse:
    """Redirect the browser back to the dashboard, carrying a sync status param.

    303 (See Other) so the browser issues a GET to the SPA rather than replaying
    the OAuth redirect. Only non-secret status codes are placed in the query.
    """
    query = urlencode(params)
    url = f"{settings.frontend_url}/dashboard"
    if query:
        url = f"{url}?{query}"
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


def _get_owned_connection(db: Session, user: User, connection_id: uuid.UUID) -> CalendarConnection:
    """Fetch a connection owned by the user or raise 404 (never reveal others')."""
    conn = get_connection(db, user.id, connection_id)
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")
    return conn


@router.get("/config", response_model=SyncConfigOut)
def sync_config(user: User = Depends(get_current_user)) -> SyncConfigOut:
    """Report non-secret sync capability flags (whether Google is configured).

    Lets the frontend hide the connect button when no OAuth client is set, so the
    user never reaches Google's "Missing required parameter: client_id" page.
    """
    return SyncConfigOut(google_configured=settings.google_configured)


@router.get("/connections", response_model=list[ConnectionOut])
def list_all_connections(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[CalendarConnection]:
    """List the current user's calendar connections (no token data)."""
    return list(list_connections(db, user.id))


@router.post("/google/connect", response_model=ConnectStartOut)
def google_connect(
    options: ConnectStartIn = ConnectStartIn(),
    user: User = Depends(get_current_user),
    provider: GoogleCalendarProvider = Depends(get_google_provider),
) -> ConnectStartOut:
    """Begin the Google OAuth flow: return the consent URL carrying signed state.

    The user's choice to copy existing events is encoded in the signed state so it
    survives the Google round-trip and can't be tampered with in the callback.
    """
    state = issue_state(user.id, _PROVIDER, push_existing=options.push_existing)
    url = provider.build_authorization_url(state=state)
    return ConnectStartOut(authorization_url=url)


@router.get("/google/callback")
def google_callback(
    code: str,
    state: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    provider: GoogleCalendarProvider = Depends(get_google_provider),
) -> RedirectResponse:
    """Complete OAuth, then send the browser back to the dashboard.

    On success the user lands on `/dashboard?sync=connected`; on a bad state or a
    provider failure, `/dashboard?sync=error&reason=<code>`. The reason is a short
    non-secret code, never provider internals or token material.
    """
    payload = OAuthCallbackIn(code=code, state=state)
    try:
        verified = verify_state(payload.state, _PROVIDER)
    except OAuthStateError:
        return _dashboard_redirect(sync="error", reason="invalid_state")
    # Defense in depth: the signed state must belong to the authenticated user.
    if verified.user_id != user.id:
        return _dashboard_redirect(sync="error", reason="invalid_state")

    try:
        result = provider.exchange_code(code=payload.code)
    except ProviderError:
        # Never surface provider internals or token material.
        logger.warning("Google code exchange failed for user %s", user.id)
        return _dashboard_redirect(sync="error", reason="connect_failed")

    # Reconnect updates the existing row's token rather than duplicating.
    conn = find_connection_by_account(
        db, user.id, _PROVIDER, result.external_account, _DEFAULT_CALENDAR_ID
    )
    encrypted = encrypt_token(result.refresh_token)
    if conn is None:
        conn = CalendarConnection(
            user_id=user.id,
            provider=_PROVIDER,
            external_account=result.external_account,
            calendar_id=_DEFAULT_CALENDAR_ID,
            encrypted_refresh_token=encrypted,
            push_existing=verified.push_existing,
        )
        db.add(conn)
    else:
        conn.encrypted_refresh_token = encrypted
        # A fresh grant invalidates the old incremental cursor.
        conn.sync_token = None
        # Reconnecting a soft-disconnected account: clear the flag and re-link via
        # the surviving mappings on the next sync. Keep the original push_existing.
        conn.disconnected_at = None
    db.commit()
    return _dashboard_redirect(sync="connected")


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    connection_id: uuid.UUID,
    remove_events: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Disconnect a calendar.

    By default the connection is soft-disconnected: its encrypted token is cleared but
    the row and its event mappings survive, so reconnecting the same account re-links
    the imported events instead of duplicating them. With `remove_events=true` the
    events imported through this connection are deleted and the connection row with it.
    """
    conn = _get_owned_connection(db, user, connection_id)
    if remove_events:
        remove_connection_and_imports(db, conn)
    else:
        soft_disconnect(db, conn)
    db.commit()


def _direction_out(result: DirectionResult) -> DirectionSummary:
    """Map a service DirectionResult to its API schema."""
    return DirectionSummary(
        created=result.created,
        updated=result.updated,
        deleted=result.deleted,
        skipped=result.skipped,
        errors=[SyncErrorItem(ref=ref, reason=reason) for ref, reason in result.errors],
    )


def _summary_out(summary: SyncSummary) -> SyncSummaryOut:
    return SyncSummaryOut(
        inbound=_direction_out(summary.inbound),
        outbound=_direction_out(summary.outbound),
    )


@router.post(
    "/connections/{connection_id}/sync",
    response_model=SyncSummaryOut,
    dependencies=[Depends(sync_rate_limit)],
)
def run_sync(
    connection_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    provider: GoogleCalendarProvider = Depends(get_google_provider),
) -> SyncSummaryOut:
    """Run a manual sync for one of the user's connections (pull-only unless outbound is on)."""
    conn = _get_owned_connection(db, user, connection_id)
    try:
        summary = sync_connection(db, user.id, conn, provider)
    except ReconnectRequiredError as exc:
        # The stored credential is dead; the user must reconnect Google.
        logger.warning("Sync needs reconnect for connection %s", conn.id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Google connection expired; please reconnect.",
        ) from exc
    except SyncError as exc:
        logger.warning("Sync failed for connection %s", conn.id)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Sync failed") from exc
    return _summary_out(summary)
