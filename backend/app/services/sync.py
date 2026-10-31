"""Sync engine: reconcile a Capaveo calendar with an external provider.

Two-way sync with last-writer-wins conflict resolution. `sync_connection` runs
the inbound pass (external -> Capaveo) then the outbound pass (Capaveo ->
external); when both sides changed a mapped event, the more recently updated side
wins wholesale (ties go to the external side). The outbound pass runs only when
`settings.sync_outbound_enabled` is on; it is off by default, which makes a sync
pull-only. Everything is scoped to the connection's owning user, and all external
data is treated as untrusted. The connection's sync token and last-synced marker
advance only after a fully successful run.
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.config import settings
from app.models.calendar_connection import (
    SYNC_STATUS_ERROR,
    SYNC_STATUS_OK,
    SYNC_STATUS_RECONNECT_REQUIRED,
    CalendarConnection,
)
from app.models.event import Event
from app.models.synced_event import SyncedEvent
from app.repositories.calendar import (
    get_synced_event,
    get_synced_event_for_local,
    list_synced_events,
)
from app.repositories.events import list_events
from app.services.crypto import TokenCryptoError
from app.services.occurrence_actuals import move_single_event_actuals
from app.services.providers.base import (
    CalendarProvider,
    ExternalEvent,
    ProviderError,
    TokenRevokedError,
)
from app.services.recurrence import RecurrenceError, as_utc, validate_rrule
from app.services.timezones import DEFAULT_ZONE, is_valid_zone

logger = logging.getLogger(__name__)

# Column limits we clamp untrusted external strings to (see models/event.py).
_TITLE_MAX = 255
_RRULE_MAX = 1024


class SyncError(Exception):
    """Raised when a sync run cannot proceed (mapped to HTTP 502/400)."""


class ReconnectRequiredError(SyncError):
    """The connection's stored credential is dead; the user must reconnect."""


@dataclass
class SyncSummary:
    """Outcome of a full sync run: one result per direction."""

    inbound: "DirectionResult"
    outbound: "DirectionResult"


@dataclass
class DirectionResult:
    """Mutable accumulator for one direction's outcome."""

    created: int = 0
    updated: int = 0
    deleted: int = 0
    skipped: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)

    def skip(self, ref: str, reason: str) -> None:
        """Record a skipped item with a human-readable reason."""
        self.skipped += 1
        self.errors.append((ref, reason))


def _decrypt_refresh_token(connection: CalendarConnection) -> str:
    """Decrypt the stored refresh token; a crypto failure means reconnect is required."""
    from app.services.crypto import decrypt_token

    try:
        return decrypt_token(connection.encrypted_refresh_token)
    except TokenCryptoError as exc:
        # Wrong/rotated key or corrupted ciphertext — the credential is unusable.
        logger.warning("Cannot decrypt stored token for connection %s", connection.id)
        raise ReconnectRequiredError("stored credential could not be read") from exc


def _validate_external(ext: ExternalEvent) -> None:
    """Validate untrusted external fields; raise SyncError with a reason if bad."""
    if not ext.external_uid:
        raise SyncError("missing external id")
    if ext.end_at < ext.start_at:
        raise SyncError("end before start")
    if ext.rrule is not None:
        if len(ext.rrule) > _RRULE_MAX:
            raise SyncError("rrule too long")
        try:
            validate_rrule(ext.rrule, ext.start_at)
        except RecurrenceError as exc:
            raise SyncError(f"invalid rrule: {exc}") from exc


def _apply_external_fields(event: Event, ext: ExternalEvent) -> None:
    """Copy validated external fields onto a local event (clamped to column sizes)."""
    if event.rrule is None and ext.rrule is None and event.actuals:
        # A one-off event's actuals stay on its only occurrence when the provider moves it.
        move_single_event_actuals(event, ext.start_at)
    event.title = (ext.title or "(no title)")[:_TITLE_MAX]
    event.description = ext.description
    event.start_at = as_utc(ext.start_at)
    event.end_at = as_utc(ext.end_at)
    event.all_day = ext.all_day
    # The zone anchors recurrence expansion, so keep only names we can resolve.
    event.tz = ext.tz if ext.tz and is_valid_zone(ext.tz) else DEFAULT_ZONE
    event.rrule = ext.rrule
    # exdates round-trip as the provider's serialized string (already validated form).
    event.exdates = ext.exdates


def _pull(
    db: Session,
    provider: CalendarProvider,
    connection: CalendarConnection,
    result: DirectionResult,
) -> str | None:
    """Fetch external changes and reconcile them into local events.

    Returns the provider's next sync token (to be persisted only after the whole
    run succeeds). Bad items are skipped with a reason, never aborting the run.
    """
    refresh_token = _decrypt_refresh_token(connection)
    try:
        change_set = provider.list_changes(
            refresh_token=refresh_token,
            calendar_id=connection.calendar_id,
            sync_token=connection.sync_token,
        )
    except TokenRevokedError as exc:
        logger.warning("Inbound fetch: credential revoked for connection %s", connection.id)
        raise ReconnectRequiredError("credential is no longer valid") from exc
    except ProviderError as exc:
        # Don't leak provider internals/tokens.
        logger.warning("Inbound fetch failed for connection %s", connection.id)
        raise SyncError("failed to fetch external changes") from exc

    for ext in change_set.events:
        _reconcile_inbound(db, connection, ext, result)

    return change_set.next_sync_token


def _reconcile_inbound(
    db: Session,
    connection: CalendarConnection,
    ext: ExternalEvent,
    result: DirectionResult,
) -> None:
    """Apply a single external change (create/update/delete) to the local store."""
    mapping = get_synced_event(db, connection.id, ext.external_uid)

    if ext.deleted:
        _handle_external_delete(db, mapping, result)
        return

    try:
        _validate_external(ext)
    except SyncError as exc:
        result.skip(ext.external_uid, str(exc))
        return

    if mapping is None:
        _create_from_external(db, connection, ext, result)
    else:
        _update_from_external(db, mapping, ext, result)


def _handle_external_delete(
    db: Session, mapping: SyncedEvent | None, result: DirectionResult
) -> None:
    """An external event was cancelled: remove the mapped local event, if any."""
    if mapping is None:
        return  # nothing mapped; deleting something we never imported is a no-op
    if mapping.event_id is not None:
        event = db.get(Event, mapping.event_id)
        if event is not None:
            db.delete(event)
    # The external side is gone, so drop the mapping too (no tombstone needed).
    db.delete(mapping)
    db.flush()
    result.deleted += 1


def _create_from_external(
    db: Session,
    connection: CalendarConnection,
    ext: ExternalEvent,
    result: DirectionResult,
) -> None:
    """Create a new local event mirroring an external one, plus its mapping."""
    event = Event(user_id=connection.user_id)
    _apply_external_fields(event, ext)
    # Imported events carry no resource costs; Time stays derived from duration.
    db.add(event)
    db.flush()  # assign event.id and updated_at
    mapping = SyncedEvent(
        connection_id=connection.id,
        event_id=event.id,
        external_uid=ext.external_uid,
        external_updated_at=ext.updated_at,
        local_updated_at=event.updated_at,
        origin="external",
    )
    db.add(mapping)
    result.created += 1


def _external_wins(event: Event, ext: ExternalEvent, mapping: SyncedEvent) -> bool:
    """Last-writer-wins decision for a both-changed conflict.

    Returns True when the external side should overwrite the local one. When both
    sides changed, the more recently updated wins; on a tie the external side is
    authoritative (deterministic tie-break, Req 4.4).
    """
    local_changed = _local_changed(event, mapping)
    external_changed = _external_changed(ext, mapping)
    if external_changed and not local_changed:
        return True
    if local_changed and not external_changed:
        return False
    # Both changed (or, defensively, neither): compare timestamps, tie -> external.
    ext_ts = as_utc(ext.updated_at) if ext.updated_at else None
    local_ts = as_utc(event.updated_at) if event.updated_at else None
    if ext_ts is None or local_ts is None:
        return True  # missing data -> external authoritative
    return ext_ts >= local_ts


def _external_changed(ext: ExternalEvent, mapping: SyncedEvent) -> bool:
    """True when the external side was updated after the last recorded sync."""
    if mapping.external_updated_at is None or ext.updated_at is None:
        return True
    return as_utc(ext.updated_at) > as_utc(mapping.external_updated_at)


def _update_from_external(
    db: Session,
    mapping: SyncedEvent,
    ext: ExternalEvent,
    result: DirectionResult,
) -> None:
    """Reconcile a mapped event's external change against any local change.

    Last-writer-wins: if the external side wins, apply it and refresh both
    watermarks (so the outbound pass sees no pending local change). If the local
    side wins, leave the event and the local watermark untouched so outbound
    pushes it, but still record that we have observed this external version.
    """
    event = db.get(Event, mapping.event_id)
    if event is None:
        # Local event was deleted (tombstone) but external edited it: edit
        # survives (Req 4.5) — recreate the local event from the external side.
        event = Event(user_id=mapping.connection.user_id)
        _apply_external_fields(event, ext)
        db.add(event)
        db.flush()
        mapping.event_id = event.id
        mapping.external_updated_at = ext.updated_at
        mapping.local_updated_at = event.updated_at
        result.updated += 1
        return

    if _external_wins(event, ext, mapping):
        _apply_external_fields(event, ext)
        db.flush()
        mapping.external_updated_at = ext.updated_at
        mapping.local_updated_at = event.updated_at
        result.updated += 1
    else:
        # Local wins the conflict: don't touch the event. Record that we've seen
        # this external version so it isn't re-evaluated, but keep the local
        # watermark stale so the outbound pass recognizes the pending local edit.
        mapping.external_updated_at = ext.updated_at
        result.skip(ext.external_uid, "local newer; kept local (last-writer-wins)")


# --- Outbound (Capaveo -> external) ----------------------------------------


def _to_external(event: Event, external_uid: str | None) -> ExternalEvent:
    """Map a local event to the normalized ExternalEvent for a provider write."""
    return ExternalEvent(
        external_uid=external_uid or "",
        title=event.title,
        description=event.description,
        start_at=as_utc(event.start_at),
        end_at=as_utc(event.end_at),
        all_day=event.all_day,
        tz=event.tz,
        rrule=event.rrule,
        exdates=event.exdates,
        updated_at=event.updated_at,
        deleted=False,
    )


def _local_changed(event: Event, mapping: SyncedEvent) -> bool:
    """True when the local event was updated after the last recorded sync."""
    if mapping.local_updated_at is None:
        return True
    return as_utc(event.updated_at) > as_utc(mapping.local_updated_at)


def _push(
    db: Session,
    provider: CalendarProvider,
    connection: CalendarConnection,
    result: DirectionResult,
) -> None:
    """Push local changes to the external calendar.

    Only locally originated events are pushed outward; events pulled in from the
    provider (origin="external") are left alone here so the two directions don't
    echo each other. Cross-side conflict handling arrives in a later slice.
    """
    refresh_token = _decrypt_refresh_token(connection)

    _push_local_deletes(db, provider, connection, refresh_token, result)
    _push_local_upserts(db, provider, connection, refresh_token, result)


def _push_local_deletes(
    db: Session,
    provider: CalendarProvider,
    connection: CalendarConnection,
    refresh_token: str,
    result: DirectionResult,
) -> None:
    """Delete external events whose mapped local event no longer exists."""
    for mapping in list(list_synced_events(db, connection.id)):
        # The DB may have SET NULL'd event_id (local event deleted) without the
        # in-session object knowing; refresh so the tombstone is visible.
        db.refresh(mapping, attribute_names=["event_id"])
        # A tombstoned mapping (event_id NULL) means the local event was deleted
        # and the external counterpart should be removed. This applies regardless
        # of which side originally created the event.
        if mapping.event_id is not None:
            continue
        try:
            provider.delete_event(
                refresh_token=refresh_token,
                calendar_id=connection.calendar_id,
                external_uid=mapping.external_uid,
            )
        except TokenRevokedError as exc:
            logger.warning("Outbound delete: credential revoked for connection %s", connection.id)
            raise ReconnectRequiredError("credential is no longer valid") from exc
        except ProviderError as exc:
            logger.warning("Outbound delete failed for mapping %s", mapping.id)
            result.skip(mapping.external_uid, "failed to delete external event")
            raise SyncError("failed to delete external event") from exc
        db.delete(mapping)
        result.deleted += 1


def _push_local_upserts(
    db: Session,
    provider: CalendarProvider,
    connection: CalendarConnection,
    refresh_token: str,
    result: DirectionResult,
) -> None:
    """Create/update external events for local ones owned by the connection's user."""
    for event in list_events(db, connection.user_id):
        mapping = get_synced_event_for_local(db, connection.id, event.id)
        # Push when the local side changed since the last sync. This covers both
        # unmapped new events and mapped events where local won a conflict. When
        # the external side won inbound, it refreshed local_updated_at, so this
        # is False and we don't echo the change back.
        if mapping is not None and not _local_changed(event, mapping):
            continue

        external_uid = mapping.external_uid if mapping else None
        try:
            new_uid = provider.upsert_event(
                refresh_token=refresh_token,
                calendar_id=connection.calendar_id,
                external_uid=external_uid,
                event=_to_external(event, external_uid),
            )
        except TokenRevokedError as exc:
            logger.warning("Outbound upsert: credential revoked for connection %s", connection.id)
            raise ReconnectRequiredError("credential is no longer valid") from exc
        except ProviderError as exc:
            logger.warning("Outbound upsert failed for event %s", event.id)
            result.skip(str(event.id), "failed to push event")
            raise SyncError("failed to push event") from exc

        if mapping is None:
            db.add(
                SyncedEvent(
                    connection_id=connection.id,
                    event_id=event.id,
                    external_uid=new_uid,
                    external_updated_at=event.updated_at,
                    local_updated_at=event.updated_at,
                    origin="local",
                )
            )
            result.created += 1
        else:
            mapping.external_uid = new_uid
            mapping.local_updated_at = event.updated_at
            mapping.external_updated_at = event.updated_at
            result.updated += 1


# --- Orchestration ---------------------------------------------------------


def sync_connection(
    db: Session,
    user_id: uuid.UUID,
    connection: CalendarConnection,
    provider: CalendarProvider,
) -> SyncSummary:
    """Run a full sync for one connection owned by `user_id`.

    Inbound runs first (applying last-writer-wins), then outbound pushes local
    winners if `settings.sync_outbound_enabled` is on. With it off, the run never
    writes to the provider and the outbound summary stays empty. The provider
    sync token and `last_synced_at` are persisted only if the whole run succeeds;
    a mid-run failure rolls back and leaves the cursor unadvanced so no external
    change is skipped on the next attempt.
    """
    if connection.user_id != user_id:
        # Defense in depth; routers already scope to the owner.
        raise SyncError("connection does not belong to the user")

    inbound = DirectionResult()
    outbound = DirectionResult()
    try:
        next_token = _pull(db, provider, connection, inbound)
        if settings.sync_outbound_enabled:
            _push(db, provider, connection, outbound)
        else:
            logger.debug("Outbound sync disabled; not pushing connection %s", connection.id)
    except ReconnectRequiredError as exc:
        db.rollback()
        _record_failure(db, connection, SYNC_STATUS_RECONNECT_REQUIRED, str(exc))
        raise
    except SyncError as exc:
        db.rollback()
        _record_failure(db, connection, SYNC_STATUS_ERROR, str(exc))
        raise

    # Advance the cursor and mark success atomically with the reconciled rows.
    connection.sync_token = next_token
    connection.last_synced_at = datetime.now(UTC)
    connection.last_sync_status = SYNC_STATUS_OK
    connection.last_sync_error = None
    db.commit()
    return SyncSummary(inbound=inbound, outbound=outbound)


def _record_failure(db: Session, connection: CalendarConnection, status: str, reason: str) -> None:
    """Persist a failure outcome after the run rolled back. Never stores token data."""
    connection.last_sync_status = status
    connection.last_sync_error = reason[:255]
    connection.last_error_at = datetime.now(UTC)
    db.commit()
