"""Provider-agnostic contract for external calendar sync.

The sync engine talks only to these types, so adding Microsoft/Apple later means
implementing `CalendarProvider` without touching the engine.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


class ProviderError(Exception):
    """Raised when an external provider call fails (mapped to HTTP 502 upstream)."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class TokenRevokedError(ProviderError):
    """The stored OAuth credential is dead (revoked/expired). The user must reconnect."""


class NotOrganizerError(ProviderError):
    """The user doesn't organize an event, so the sync skips (not aborts) the push."""


@dataclass(frozen=True)
class OAuthResult:
    """Outcome of an OAuth authorization-code exchange."""

    refresh_token: str
    external_account: str  # provider account identifier (email/subject)


@dataclass
class ExternalEvent:
    """Normalized external calendar event, provider details stripped out.

    Recurrence uses the same representation as Capaveo events: a single RRULE
    string plus a comma-separated EXDATE string (see services/recurrence.py).
    """

    external_uid: str
    title: str
    description: str | None
    start_at: datetime
    end_at: datetime
    all_day: bool
    tz: str
    rrule: str | None
    exdates: str | None
    updated_at: datetime | None
    # True when the provider reports the event as deleted/cancelled.
    deleted: bool = False
    # Set when this event is an override of one occurrence of a recurring series:
    # the parent series' external uid and the UTC instant of the occurrence it
    # replaces. `deleted` with these set is a cancelled occurrence; not-deleted is
    # a moved/edited occurrence. Both None for ordinary events.
    recurring_event_uid: str | None = None
    original_start: datetime | None = None


@dataclass
class ChangeSet:
    """A batch of external changes plus the cursor for the next incremental pull."""

    events: list[ExternalEvent] = field(default_factory=list)
    next_sync_token: str | None = None


class CalendarProvider(Protocol):
    """What the sync engine needs from any external calendar provider."""

    def build_authorization_url(self, *, state: str) -> str:
        """Return the provider URL the user is redirected to, carrying CSRF state."""
        ...

    def exchange_code(self, *, code: str) -> OAuthResult:
        """Exchange an authorization code for a refresh token + account id."""
        ...

    def list_changes(
        self, *, refresh_token: str, calendar_id: str, sync_token: str | None
    ) -> ChangeSet:
        """Fetch changed events incrementally; fall back to a window when stale."""
        ...

    def upsert_event(
        self,
        *,
        refresh_token: str,
        calendar_id: str,
        external_uid: str | None,
        event: ExternalEvent,
    ) -> str:
        """Create or update an external event; return its external id."""
        ...

    def delete_event(self, *, refresh_token: str, calendar_id: str, external_uid: str) -> None:
        """Delete an external event."""
        ...
