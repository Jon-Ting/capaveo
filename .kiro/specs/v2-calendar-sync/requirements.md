# Capaveo V2 — Calendar Sync Requirements

## Overview

This spec adds **two-way calendar sync** to Capaveo, starting with **Google Calendar**. Sync lets a
user connect an external calendar, pull its events into Capaveo (so their forecast reflects real
commitments), and push Capaveo events back out.

Scope decisions locked with the product owner:

1. **Google first.** Microsoft (Graph) and Apple (CalDAV) come in later slices on the same
   abstraction, and are out of scope for this spec's acceptance.
2. **Conflict policy: last-writer-wins by `updated_at`.** When both sides changed the same event
   since the last sync, the more recently updated side wins wholesale. No per-field merge.
3. **Manual sync for now.** Sync runs on an explicit user-triggered endpoint. No background
   scheduler, worker, or webhooks in this spec (deferred to a later slice).

Every feature is single-user in practice but schema stays `user_id`-keyed. Per-user data isolation
is mandatory on every new query path — never deferrable. External calendar data and OAuth tokens are
treated as untrusted / sensitive throughout.

---

## Requirement 1 — Connect a Google account (OAuth)

**User story:** As a user, I want to securely connect my Google Calendar, so Capaveo can sync events
without me handing over my password.

### Acceptance criteria
1.1. THE SYSTEM SHALL implement the Google OAuth2 authorization-code flow, requesting only the
     calendar scopes required for read/write of the user's events.
1.2. THE SYSTEM SHALL store the resulting refresh token **encrypted at rest**, scoped to the current
     user, and SHALL NEVER log or return a token value.
1.3. THE SYSTEM SHALL validate the OAuth `state` parameter to prevent CSRF on the callback, and SHALL
     reject a callback whose state does not match a pending connection for the current user.
1.4. WHEN the callback succeeds, THE SYSTEM SHALL persist a `CalendarConnection` row recording the
     provider, the external account identifier, the selected calendar, and sync bookkeeping fields.
1.5. THE SYSTEM SHALL let the user list their connections and disconnect one, and disconnecting SHALL
     delete the stored tokens and the connection's synced-event mappings.
1.6. THE OAuth client id and client secret SHALL be read from environment settings by key name only,
     never hardcoded or committed.
1.7. ALL connection queries SHALL be scoped to the current user; another user's connection SHALL be
     indistinguishable from a non-existent one (404, not 403).

---

## Requirement 2 — Inbound sync (Google → Capaveo)

**User story:** As a user, I want my Google events pulled into Capaveo, so my forecast reflects what's
actually on my calendar.

### Acceptance criteria
2.1. WHEN the user triggers a sync, THE SYSTEM SHALL fetch changed events from Google using an
     incremental sync token where available, falling back to a bounded time-window full fetch when no
     valid token exists.
2.2. THE SYSTEM SHALL map each external event to a Capaveo `Event` (title, description, start/end,
     all-day, timezone, recurrence RRULE/EXDATE) via the existing recurrence representation.
2.3. THE SYSTEM SHALL record a mapping between each Capaveo event and its external event id (per
     connection) so subsequent syncs update rather than duplicate.
2.4. THE SYSTEM SHALL treat all fetched fields as untrusted: validate the RRULE via the existing
     `validate_rrule`, clamp/validate string lengths, and skip (with a recorded reason) any event that
     fails validation rather than aborting the whole sync.
2.5. WHEN an external event is deleted/cancelled, THE SYSTEM SHALL remove or tombstone the mapped
     Capaveo event on the next sync.
2.6. Imported events SHALL carry no resource costs by default (Time is still derived from duration);
     energy/money remain user-supplied later.
2.7. ALL created/updated events SHALL be owned by the current user.

---

## Requirement 3 — Outbound sync (Capaveo → Google)

**User story:** As a user, I want events I create in Capaveo pushed to Google, so my external calendar
stays complete.

### Acceptance criteria
3.1. WHEN the user triggers a sync, THE SYSTEM SHALL create/update the external event for each locally
     originated Capaveo event that is mapped to the connection.
3.2. THE SYSTEM SHALL map Capaveo recurrence (RRULE/EXDATE) to the external event's recurrence.
3.3. WHEN a Capaveo event mapped to the connection is deleted, THE SYSTEM SHALL delete the
     corresponding external event on the next sync.
3.4. THE SYSTEM SHALL record the external id and last-synced marker for each pushed event so it is not
     duplicated on the next run.
3.5. THE SYSTEM SHALL only ever push events owned by the current user.

---

## Requirement 4 — Conflict resolution (last-writer-wins)

**User story:** As a user, I want a predictable rule when the same event changed on both sides, so
sync never silently corrupts my data.

### Acceptance criteria
4.1. WHEN a mapped event changed on both Capaveo and Google since the last successful sync, THE SYSTEM
     SHALL resolve by comparing the two sides' last-updated timestamps and applying the more recent
     side's version wholesale (last-writer-wins).
4.2. THE SYSTEM SHALL compare timestamps in UTC to avoid timezone skew.
4.3. THE SYSTEM SHALL record, per synced event, the timestamp/version observed at last sync so the
     next run can detect which side(s) changed.
4.4. WHERE the two timestamps are equal, THE SYSTEM SHALL treat the external side as authoritative
     (deterministic tie-break) and SHALL NOT loop-update.
4.5. THE SYSTEM SHALL NOT delete data on both sides as a conflict outcome; a delete-vs-edit conflict
     SHALL resolve to the edit surviving (no destructive surprise).

---

## Requirement 5 — Manual sync trigger + status

**User story:** As a user, I want to run a sync on demand and see how it went, so I stay in control
without a background process.

### Acceptance criteria
5.1. THE SYSTEM SHALL expose an authenticated endpoint that runs a full inbound+outbound sync for one
     of the current user's connections and returns a summary (created, updated, deleted, skipped, and
     per-skip reasons) per direction.
5.2. THE SYSTEM SHALL record `last_synced_at` and the latest sync token on the connection after a
     successful run.
5.3. WHEN a sync fails partway, THE SYSTEM SHALL surface a clear error and SHALL NOT leave the
     connection's sync token advanced past unprocessed changes.
5.4. THE endpoint SHALL be idempotent enough that running it twice with no external/local changes
     produces no duplicate events and reports zero net changes on the second run.
5.5. THE trigger SHALL only operate on connections owned by the current user.
5.6. No background scheduler, worker, or webhook receiver is in scope; automation is deferred.

---

## Requirement 6 — Secrets & security hardening for sync

**User story:** As the operator of a service holding personal data and third-party credentials, I want
tokens and secrets handled safely, so a breach doesn't hand over users' calendars.

### Acceptance criteria
6.1. OAuth refresh tokens SHALL be encrypted at rest using a key sourced from environment settings;
     the app SHALL refuse to enable sync (or hard-error) in a non-dev environment if the key is unset
     or left at a dev default.
6.2. No token, client secret, or encryption key value SHALL appear in logs or API responses; secrets
     are referenced by env key name only.
6.3. THE SYSTEM SHALL validate any outbound request targets (OAuth/token/API endpoints) against the
     expected Google hosts; SSL verification SHALL never be disabled.
6.4. Newly added dependencies SHALL be pinned to exact versions and be well-known, maintained
     packages; `uv.lock` SHALL be committed.
6.5. THE `.env.example` SHALL document the new keys with empty placeholders and no real values.

---

## Out of scope for this spec

Microsoft (Graph) and Apple (CalDAV) providers; background/scheduled sync, workers, and webhooks;
per-field conflict merge; per-occurrence recurrence overrides for synced events; mapping external
attendees/reminders/attachments; syncing resource costs (energy/money) to/from external events;
multiple calendars per connection in a single run beyond the selected calendar. These are deferred to
later slices.
