"""Calendar-sync routes: connect/disconnect a Google account, list connections.

All endpoints are scoped to the authenticated user. OAuth refresh tokens are
encrypted before storage and never returned. The manual sync trigger arrives in
a later slice.
"""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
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
    ConnectStartOut,
    DirectionSummary,
    OAuthCallbackIn,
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


def _get_owned_connection(db: Session, user: User, connection_id: uuid.UUID) -> CalendarConnection:
    """Fetch a connection owned by the user or raise 404 (never reveal others')."""
    conn = get_connection(db, user.id, connection_id)
    if conn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")
    return conn


@router.get("/connections", response_model=list[ConnectionOut])
def list_all_connections(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[CalendarConnection]:
    """List the current user's calendar connections (no token data)."""
    return list(list_connections(db, user.id))


@router.post("/google/connect", response_model=ConnectStartOut)
def google_connect(
    user: User = Depends(get_current_user),
    provider: GoogleCalendarProvider = Depends(get_google_provider),
) -> ConnectStartOut:
    """Begin the Google OAuth flow: return the consent URL carrying signed state."""
    state = issue_state(user.id, _PROVIDER)
    url = provider.build_authorization_url(state=state)
    return ConnectStartOut(authorization_url=url)


@router.get("/google/callback", response_model=ConnectionOut)
def google_callback(
    code: str,
    state: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    provider: GoogleCalendarProvider = Depends(get_google_provider),
) -> CalendarConnection:
    """Complete OAuth: validate state, exchange the code, store an encrypted token."""
    payload = OAuthCallbackIn(code=code, state=state)
    try:
        state_user_id = verify_state(payload.state, _PROVIDER)
    except OAuthStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OAuth state"
        ) from exc
    # Defense in depth: the signed state must belong to the authenticated user.
    if state_user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="OAuth state does not match user"
        )

    try:
        result = provider.exchange_code(code=payload.code)
    except ProviderError as exc:
        # Never surface provider internals or token material.
        logger.warning("Google code exchange failed for user %s", user.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to connect Google account"
        ) from exc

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
        )
        db.add(conn)
    else:
        conn.encrypted_refresh_token = encrypted
        # A fresh grant invalidates the old incremental cursor.
        conn.sync_token = None
    db.commit()
    db.refresh(conn)
    return conn


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    connection_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Disconnect: delete the connection, its encrypted token, and its mappings."""
    conn = _get_owned_connection(db, user, connection_id)
    # SyncedEvent rows cascade via the relationship / FK ondelete.
    db.delete(conn)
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
