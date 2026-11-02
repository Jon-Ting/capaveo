# Capaveo Review Remediation — Design notes

Short design passes for the heavier tasks in `tasks.md`. Each task adds its own section.

## 1.1 Time zones

**Model.** `users.timezone` (IANA name, `VARCHAR(64) NOT NULL DEFAULT 'UTC'`) is the zone for
the user's days, weeks, months, budgets and forecast. Events keep their own `tz`: it anchors a
recurring series' wall-clock time. A second column, `users.tz_backfill_pending`, drives the
one-off data fix described below.

**Validation.** `services/timezones.py` checks names against `zoneinfo.available_timezones()`
(cached, minus `localtime`, which is the server's own zone). The `TimeZoneName` schema type
applies it to `RegisterRequest.timezone`, the new `UserUpdate.timezone`, `EventBase.tz` and,
through `EventCreate`, the CSV `tz` cell. Unknown names return 422 (or skip the CSV row).
Inbound sync stores Google's zone only when it is valid, otherwise `UTC`. Stored values are
resolved with `zone_info()`, which falls back to UTC with a warning, so a bad legacy value
can't break every request. The backend now depends on `tzdata`: the Debian trixie image ships
without the legacy link names (`Asia/Calcutta`, `America/Indianapolis`, `US/Eastern`), and
Chrome reports some of them, so sign-up from those zones would otherwise fail.

**API.** `/auth/me` and `/auth/register` return `timezone`. Register takes an optional
`timezone` (the UI sends `Intl.DateTimeFormat().resolvedOptions().timeZone`); without it the
user gets UTC. `PATCH /auth/me {timezone}` changes it. On events, `tz` becomes optional: an
omitted `tz` on create means the user's zone, and on update it means "unchanged". The
response shapes and period key formats stay the same.

**Recurrence.** `expand_occurrences(..., tz)` converts `dtstart` to the event's zone, expands
the rule there and returns UTC instants. dateutil keeps the wall-clock time, so a weekly 09:00
Sydney series stays at 09:00 across 4 Oct 2026 and 4 Apr 2027. EXDATEs stay UTC instants that
match an occurrence exactly; `cancel_occurrence` now stores them normalised to UTC. Changing an
event's `tz` moves its cancelled dates to the matching occurrences of the re-anchored series
(nearest occurrence within 3 h; a DST or offset change moves an occurrence by at most 2 h).

**Periods.** `bucket_key(dt, granularity, tz)` converts the instant to the user's zone and keys
by local date: `YYYY-MM-DD`, the local Monday, `YYYY-MM`, `YYYY`. The aggregates endpoint
passes the user's zone, and budget breaches are evaluated on those buckets, so budgets use
local periods with no further change. The forecast builds its boundaries from local dates
(local midnight, Monday 00:00, the 1st at 00:00), shifts them by calendar date and converts
them to UTC, so a DST week is 167 h or 169 h long. `start` and `end` are returned in UTC. The
forecast still starts at the next full period; 1.7 changes that.

**Data migration.** When the migration runs, existing users have no zone yet, so copying "the
user's zone" onto their events would do nothing. Instead:

- The migration adds both columns and sets `tz_backfill_pending = true` for every existing
  user. Accounts created after it start with `false`, because the form now sends real zones.
- The first time a pending user sets a non-UTC zone (`PATCH /auth/me`), the same transaction
  re-anchors that user's events that are on `UTC`, timed (not all-day) and not linked to a
  calendar connection (no `synced_events` row). Their `tz` becomes the new zone, their
  cancelled dates move as described above, and the flag is cleared.
- Choosing UTC changes nothing and leaves the flag set, so a later non-UTC choice still runs
  the fix. After it has run once it never runs again. Later zone changes only change how
  periods are grouped, not existing events.
- The nav bar shows a time zone picker and, when the stored zone differs from the browser's,
  a "Use <browser zone>" button. That is how an existing user triggers the fix.

Limits: CSV rows imported without a `tz` cell were also stored as UTC and can't be told apart
from form-created events, so they are re-anchored too. Events from a disconnected calendar
lost their `synced_events` link. Google sends a zone for timed events, so most of those that
are still on UTC are all-day events, which the fix skips. All-day events are left for 1.6.

**Frontend.** Register sends the browser zone. The event form sends the browser zone on create
and the event's existing `tz` on edit. The "known limitation" comments in `lib/datetime.ts` and
`lib/intensity.ts` go. The calendar still renders in the browser's zone, so if the stored zone
differs (when travelling), calendar days and totals can disagree; FullCalendar needs a plugin
for named zones, so that is left for later. Calendar cell keys are fixed in 1.2.

## 1.4 Per-occurrence actuals

**Model.** Actuals move out of `event_costs` into a new table, `occurrence_actuals`: `id`,
`event_id` (FK, `ON DELETE CASCADE`), `occurrence_start` (timestamptz), `resource_type_id`,
`actual_amount NUMERIC(12,2) NOT NULL`, unique on `(event_id, occurrence_start,
resource_type_id)`. `occurrence_start` is the occurrence's UTC start exactly as
`/events/occurrences` returns it, so it matches the series expanded in the event's zone (1.1).
The unique constraint is checked at commit, so moving several actuals in one transaction can't
trip over itself. There is no `user_id`: rows belong to an event and every read goes through the
user's events, as cost rows do. `event_costs` keeps only the estimate; its `actual_amount`
column is dropped.

All events use the table. A one-off event has one occurrence, at its start, so its actuals are
keyed there. That keeps one code path in aggregation, calibration and the form.

**When an actual counts.** Only while its occurrence exists. Aggregation attaches each row to
the expanded occurrence with the same instant; calibration keeps the rows whose instant is a
live occurrence. A row whose occurrence is later cancelled, or moved away by an edit or a sync,
stays stored but stops counting. Past and future occurrences can both take an actual (a prepaid
ticket's money is known in advance); the fix is that an actual belongs to one occurrence only.

**API.**
- `GET /events/{id}/actuals?occurrence_start=…` and `PUT /events/{id}/actuals` with
  `{occurrence_start, actuals: [{resource_key, actual_amount}]}`. PUT replaces that occurrence's
  actuals, so a resource left out is cleared. Both return `{event_id, occurrence_start, actuals}`.
- 404 when the user doesn't own the event. 422 when `occurrence_start` isn't a live (expanded,
  not cancelled) occurrence, a resource appears twice, or money is negative.
- `costs[].actual_amount` leaves `EventCreate`, `EventUpdate` and `EventOut`; sending it is a
  422, so an outdated client can't lose an actual silently. In `OccurrenceOut.costs` it is that
  occurrence's actual. A resource with an actual but no estimate is listed with an estimate of
  0, which is how totals already count it.

**Variance and calibration.** Bucket and tag variance is Σ(actual − estimate) over the
occurrences that logged an actual for that resource, and stays null where none did. The tag
breakdown panel sums those per-bucket variances instead of subtracting every estimate from the
logged actuals. Calibration takes one sample per occurrence and resource with an actual, paired
with the event's current estimate (0 if none). Its date range filters by occurrence start, which
for one-off events is the event start, as before.

**Moving actuals.**
- A one-off event whose start is edited, in the form or by an inbound sync, keeps its actuals
  on its new start.
- When a series' zone changes (`update_event`, and the 1.1 backfill in `services/users.py`), its
  actuals move to the nearest occurrence within 3 h, as its cancelled dates do
  (`reanchor_instants` in `recurrence.py`, now shared by both). If two actuals would land on one
  occurrence (possible only when occurrences are under 6 h apart), that event's actuals stay put.
- Changing a series' start or rule, in the form or by an inbound sync, leaves its actuals at
  their old instants. They stop counting but aren't deleted; 3.5 should shift them together
  with the cancelled dates.
- Deleting an event deletes its actuals.

**Data migration.** Every non-null `event_costs.actual_amount` becomes one row:
- One-off event: at its start.
- Series: the old value applied to every occurrence, so it has to go to one. It goes to the
  latest live occurrence that started at or before the event's `updated_at`. The event was last
  saved no earlier than when the actual was logged, so that is the latest occurrence the user can
  have meant. If none had started by then, the first live occurrence. If the rule can't be
  expanded or has no live occurrence, the series start (kept, though it won't count).
- The expansion mirrors `recurrence.py` (rule in the event's zone, EXDATEs as UTC instants) and is
  inlined in the migration, so later app changes can't alter what it did.

Downgrade re-adds the column and copies back, per event and resource, the actual of the latest
occurrence (adding a zero-estimate cost row where an event has an actual but no estimate), then
drops the table. Other occurrences' actuals are lost on downgrade, because the old schema holds
one value per series.

**CSV.** The export's `energy_actual` and `money_actual` hold a one-off event's actuals and stay
blank for a series, whose actuals are per occurrence and don't fit one row per event (6.3 adds
them). On import, a row's actuals go on a one-off event's start. For a series row, as in an older
export, they go on the latest occurrence that has started by import time, else the first: the
migration's rule, with the import as the save.

**Frontend.** The form's actuals section names the occurrence the user clicked ("Actuals for Mon,
9 Nov 2026"), is seeded from `GET …/actuals`, and saves with `PUT …/actuals` only when changed.
It saves before the event update, so the actuals go on the occurrence that was clicked even if
the same save moves a one-off event (whose actuals then follow it).
## 2.1 The event form keeps the fields it doesn't edit

**Problem recap.** A PUT replaces the whole event. The form never sent `description`, so a save
wiped it; the repeat editor only understood FREQ/INTERVAL/COUNT/UNTIL, so a Google rule like
`FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR` ("every weekday") became plain weekly and the series' EXDATEs
were cleared. 1.6 and 1.1 already keep `all_day` and `tz` through the form; this task makes the
backend stop clobbering omitted fields and the form stop losing the description and custom rules.

**Backend — omitted means unchanged.** `EventUpdate` no longer inherits the required fields of
`EventBase`; every field is optional and defaults are absent, not neutral values. `update_event`
reads `payload.model_fields_set` and applies only the fields the client actually sent. The
effective new start/rrule/tz (used to decide whether to drop or re-anchor EXDATEs and move
actuals) fall back to the event's current value when omitted. A field explicitly sent as `null`
(e.g. `description: null`, `rrule: null`) still clears/removes, because it is in
`model_fields_set`. Validation that spans fields runs on the effective values: end ≥ start is
checked against whichever of start/end is being changed combined with the stored other side, and
the rrule is validated against the effective start. `costs` and `tag_ids` are replaced only when
present, so a client that sends just `{title}` keeps its costs and tags.

**Frontend — description and custom rules.**
- A `description` textarea is shown and edited; the form always sends it (so clearing it works).
- The repeat section round-trips rules the structured editor can't represent. `parseRrule`
  already returns `null` for a BYDAY/BYMONTH/etc. rule. When the event has an rrule but the editor
  can't represent it, the form shows a read-only "Custom repeat (from Google)" row with the raw
  rule and a button to replace it with the simple editor, and sends the original rrule string back
  untouched. Only when the user switches to the simple editor (or toggles Repeats off) does the
  form send a composed/absent rule. This keeps a weekday series and its EXDATEs intact on an edit
  that doesn't touch recurrence.

**Tests.** Backend: a PUT with only `{title}` keeps description, all_day, tz, rrule, costs and
tags; an explicit `description: null` clears it; a weekday rrule and its EXDATEs survive a
title-only edit. Frontend: a round trip of a BYDAY rule plus a description — editing the title and
saving sends the original rrule and the description unchanged; editing the description saves the
new text.

## 2.2 Patch Google events instead of replacing them

**Problem recap.** `upsert_event` sends a PUT for an existing event with a stripped-down body
(`_to_google`: summary, description, start/end, recurrence). Google's update call replaces the
whole resource, so a push silently clears attendees, location, conferencing, reminders and any
other field Capaveo never models. 1.6 already fixed `_to_google` to emit local calendar dates for
all-day events; this task keeps that mapping but changes *how* the update is written.

**Create vs update.** A create (no `external_uid`) stays a POST of the full `_to_google` body —
there is no existing event to preserve. An update (with `external_uid`) becomes a PATCH to
`/events/{id}`. Google's `patch` is a JSON-merge: fields present in the body are replaced, fields
absent are left as they are. So the PATCH body carries only the fields Capaveo manages — the same
set `_to_google` produces — and everything else on the Google event survives. `description` is
always sent (Capaveo owns it; a cleared description should clear it on Google, and `null` is a
valid merge value that does so). `recurrence` is sent only when the event has a rule, matching the
POST body, so a non-recurring local event never writes an empty `recurrence` over Google's.

**Organizer guard.** Google rejects (403) a write to an event the user doesn't organize, and even
where it's allowed, overwriting a shared event's Capaveo-managed fields isn't wanted. Before a
PATCH, the provider GETs the event and checks `organizer.self == true` (Google sets `self` on the
organizer node for the calendar owner). When the user isn't the organizer the provider skips the
write and signals it with a new `NotOrganizerError(ProviderError)`. A 404 on that GET (the event
vanished server-side) is also treated as a skip rather than a hard failure. The GET uses the same
host-guarded `_request` path; its response is untrusted, so organizer detection reads only the
boolean `self` flag and defaults to "not organizer" when the node is missing or malformed.

**Surfacing the skip.** `_push_local_upserts` catches `NotOrganizerError` and records it with the
existing `result.skip(ref, reason)`, so it lands in `DirectionResult.skipped` / `errors` and flows
out through `DirectionSummary` (`skipped` + `errors[]` in `schemas/calendar_sync.py` and
`types.ts`) with no schema change. Unlike a generic `ProviderError`, a skip does **not** abort the
run or roll back the inbound pass — one unowned event mustn't stop the rest of the sync. The
mapping is left untouched (its watermark stays stale) so a later sync retries once ownership or the
event changes; this is consistent with 2.5's "skip failed events, keep going" direction.

**Why GET-then-PATCH and not blind PATCH.** A blind PATCH would still clobber nothing extra (merge
semantics), but it would 403 on an unowned event and, per 2.5's current behaviour, abort the whole
run. Reading organizer status first lets us skip cleanly and report the event rather than failing
the sync. The extra GET is one call per changed, already-mapped event, which is bounded by how many
local events changed since the last sync.

**Tests.** `test_google_provider.py`: an update issues a GET then a PATCH to `/events/{id}` (not a
PUT), and the PATCH body carries exactly the Capaveo-managed fields (summary, description,
start/end, recurrence when present) and omits others; a create still POSTs; an update where
`organizer.self` is false (or absent) raises `NotOrganizerError` and sends no PATCH; a 404 on the
pre-PATCH GET also raises `NotOrganizerError`. `test_sync_outbound`: a `NotOrganizerError` from the
provider is recorded as a skip in the outbound summary and doesn't abort the run or the inbound
results.

## 2.3 Single-occurrence changes and time-zone EXDATEs

**Problem recap.** Google models a changed instance of a recurring event as a *separate* event
resource that points back at its series through `recurringEventId` and carries the instance's
`originalStartTime` (the start of the occurrence it replaces). A cancelled instance arrives as
`status: cancelled` with those two fields; a moved/edited instance arrives as `status:
confirmed` with them plus its new start/end. Today `_parse_event` ignores both fields, so:
- a moved instance is imported as an extra standalone event — it counts twice, alongside the
  still-present series occurrence;
- a cancelled instance is `status: cancelled`, so it reaches `_handle_external_delete` as a
  delete of an external uid we never mapped (the instance id), which is a no-op — the
  occurrence stays on the series.

Two EXDATE bugs sit alongside this. Inbound, `_parse_recurrence` keeps the raw value after the
`:` and drops the `TZID=` param, so `EXDATE;TZID=Australia/Sydney:20261109T090000` is later read
as if it were UTC (`parse_exdates` → `datetime.fromisoformat`), landing 11 h off the real
occurrence and matching nothing. Outbound, `_to_google` emits `EXDATE:<stored ISO string>`,
i.e. `EXDATE:2026-11-09T22:00:00+00:00`, which isn't valid RFC 5545 (iCalendar wants a basic
`YYYYMMDDTHHMMSSZ` form, not an ISO string with offset).

The storage model from 1.1 is the anchor: **EXDATEs are stored as UTC instants** (comma-sep ISO
in `events.exdates`) that match an expanded occurrence exactly. So both the inbound TZID parse
and the instance→EXDATE mapping must resolve to the same UTC instant the series expansion
produces.

**New ExternalEvent fields.** `base.py`'s `ExternalEvent` gains two optional fields describing an
instance override, both defaulting to absent so every other producer/consumer is unaffected:
- `recurring_event_uid: str | None = None` — the parent series' external uid (Google's
  `recurringEventId`). When set, this event is an override of one occurrence of that series.
- `original_start: datetime | None = None` — the UTC instant of the occurrence being overridden
  (parsed from `originalStartTime`, a dateTime for timed series or a date for all-day ones, read
  in the instance's zone exactly as `_parse_dt` already does, so it matches the series'
  expanded occurrence).

A normal (non-instance) event leaves both `None`. `deleted=True` with `recurring_event_uid` set
is a *cancelled occurrence*; `deleted=False` with it set is a *moved occurrence*.

**Inbound reconcile.** `_reconcile_inbound` branches on `recurring_event_uid` before the existing
create/update/delete logic:
- It finds the parent mapping via `get_synced_event(db, connection.id, recurring_event_uid)`.
  If the parent isn't mapped yet (out-of-order delivery), the instance is skipped with a reason
  (`result.skip`) rather than mis-imported; a later sync that has the series will reprocess it
  (the instance id's own watermark is never advanced for a skip). Google pages parent before
  children within a sync, so this is the rare cross-page case.
- **Cancelled occurrence** (`deleted and recurring_event_uid`): add `original_start` (UTC) to the
  parent event's EXDATEs via the shared `parse_exdates`/`serialize_exdates`, flush, count as an
  update of the series. If an override event for this instance id was previously imported as a
  standalone (a move later cancelled), delete it and its mapping too.
- **Moved occurrence** (`not deleted and recurring_event_uid`): (a) add `original_start` to the
  parent's EXDATEs (so the series no longer yields that slot); (b) upsert a standalone local
  event for the instance keyed by the *instance's own* external uid, through the normal
  `_create_from_external` / `_update_from_external` path. The override is an ordinary one-off
  event (no rrule); it carries its own mapping (`origin="external"`) so a later edit/cancel of
  the same instance updates/removes it. Net effect: exactly one event for that date, at the
  moved time, with no double count.
- A cancelled or moved instance whose `original_start` is missing (malformed item) is skipped
  with a reason — untrusted input, fail safe rather than guess.

The parent-series EXDATE edit reuses the instance's `original_start` directly, which is already a
UTC instant matching the series occurrence, so no re-anchoring is needed. `_validate_external`
is unchanged for the override (it's a normal timed event); the cancelled-instance path skips it
(no start/end to validate), like the existing delete path.

**Inbound EXDATE TZID parse.** `_parse_recurrence` learns to resolve each EXDATE value in its
declared zone instead of passing the raw basic-format string through. For each `EXDATE` line it
reads the optional `TZID=<zone>` param, parses each comma value with `_parse_ical_dt(value, tz)`,
and stores the result as a UTC ISO instant — the same representation `events.exdates` already
holds. `_parse_ical_dt` handles the three RFC 5545 forms: `…Z` (UTC), `YYYYMMDDTHHMMSS` (floating
→ read in `tz`, or UTC when no TZID), and `YYYYMMDD` (date-only all-day → local midnight in `tz`,
matching `_parse_dt`). An unknown TZID falls back to UTC with a warning via `zone_info` (never
raises — untrusted input). The result is a comma-sep UTC-ISO string, so downstream `parse_exdates`
and the 1.1 occurrence matching keep working unchanged, and a Sydney EXDATE now lands on the real
occurrence.

**Outbound EXDATE emission.** `_to_google` stops emitting the stored ISO string verbatim. Capaveo
stores EXDATEs as UTC instants, so it emits the RFC 5545 UTC basic form:
`EXDATE:<YYYYMMDDTHHMMSSZ>,<…>` (one line, comma-joined, matching how Google groups them). This
is unambiguous and needs no TZID. A new `format_ical_utc(dt)` in `recurrence.py` renders one
instant; `_to_google` maps the stored exdates through `parse_exdates` (which already yields UTC
datetimes) and joins. The `TZID=<tz>:YYYYMMDDTHHMMSS` form is supported on the *parse* side
(inbound) for what Google sends; on emit we use the UTC `…Z` form since that's what our storage
is, which the task allows ("or UTC `…Z`").

**Why not model overrides as a richer structure.** Per-occurrence field overrides are explicitly
V2+/out of scope (`product.md`, `tech.md`). Representing a moved instance as EXDATE-on-series +
standalone event keeps Capaveo's existing two-concept model (a series with cancelled dates; and
plain events) and the aggregation/forecast code untouched, while giving the correct per-period
totals. Pushing these overrides *back* to Google (re-creating `recurringEventId` instances) is
not in scope here — outbound is inbound-only until Phase 2 finishes (D6), and 2.4 governs what
gets pushed; this task only fixes the outbound EXDATE *format* for series Capaveo already pushes.

**Tests.** Provider unit (`test_google_provider.py`): `_parse_event` on a cancelled-instance item
(status cancelled + `recurringEventId` + `originalStartTime`) sets `deleted`,
`recurring_event_uid`, `original_start`; on a moved-instance item (confirmed) sets
`recurring_event_uid`, `original_start` and the new start; `_parse_recurrence` resolves a
`TZID=Australia/Sydney` EXDATE to the right UTC instant; `_to_google` emits
`EXDATE:…Z` basic form. Inbound engine (`test_sync_inbound.py`): a cancelled Sydney occurrence
adds an EXDATE to the mapped series and removes no series; a moved Sydney occurrence adds the
EXDATE and creates exactly one standalone override mapped by the instance id (so the date isn't
double-counted); an instance whose parent isn't mapped yet is skipped; a later cancel of a
previously-moved instance removes the override event.

## 2.4 Push only what the user expects

**Problem recap.** Outbound (`_push_local_upserts`) iterates *every* event the connection's
user owns and pushes any that look locally changed. On a first connect that is the user's whole
history — private events included — copied into the primary Google calendar. Worse, an event
imported through connection A carries an `origin="external"` mapping on A but **no** mapping on a
second connection B, so B's outbound pass treats it as a brand-new local event and pushes A's
events into B's account. Finally, disconnect (`db.delete(conn)`) cascades the `synced_events`
rows away, so the events survive but their Google links are gone; a reconnect re-pushes all of
them as new, duplicating everything on both sides.

Outbound is off by default (D6) and local dev has no Google client, so none of this fires until a
real account is connected with `SYNC_OUTBOUND_ENABLED=true`. This task makes outbound safe before
re-enabling it.

**Decision 1 — opt in to copying existing events.** A new `CalendarConnection.push_existing`
(bool, `NOT NULL DEFAULT false`) records the user's choice at connect time. `POST
/sync/google/connect` takes an optional `push_existing` (default false) carried through the signed
OAuth state, so the value the user picked survives the Google round-trip and can't be tampered
with in the callback. On connect the flag is stored on the connection (reconnect leaves an
existing connection's flag untouched).

`_push_local_upserts` gates the *first* push of an unmapped local event on this flag: with
`push_existing=false`, an event that has no mapping on this connection is skipped (it is a
pre-existing or private event the user chose not to copy). Events that already have a mapping on
this connection still push edits/deletes as before, so turning the flag off never strands an
already-synced event. With `push_existing=true`, first connect behaves as it does today and seeds
Google from the local calendar.

**Decision 2 — never push another connection's imports.** Outward push is for events that
originated locally *or* were imported through **this** connection. Before pushing an unmapped
event, `_push_local_upserts` checks whether any `synced_events` row with `origin="external"`
exists for that event on a *different* connection; if so the event is skipped with a reason. A new
repository helper `event_has_external_origin_elsewhere(db, connection_id, event_id)` answers this
with a single user-scoped query (reached through the event's connections, never by event id
alone). An edit of an event imported through *this* connection still pushes back to this
connection (its mapping is on this connection, origin or not), preserving the existing
"edited import is pushed" behaviour.

Combined gate for an **unmapped** local event: push only when `push_existing` is true **and** the
event isn't an external import from another connection. A **mapped** event on this connection is
unchanged by this task (its push/delete still depends only on `_local_changed`).

**Decision 3 — disconnect keeps the links so reconnect re-links.** Disconnect gains a mode:
- `DELETE /sync/connections/{id}?remove_events=false` (default, "keep imported events"): the
  connection is *soft-disconnected* rather than deleted. Its `encrypted_refresh_token` is cleared
  (`b""`), `sync_token` is nulled, and a new `disconnected_at` timestamp is set. The
  `synced_events` rows — and the imported events — are left intact, so the Google event ids are
  preserved.
- `?remove_events=true` ("remove them"): the connection's imported events (its `synced_events`
  rows with `origin="external"` and a live `event_id`) are deleted, then the connection row is
  deleted (cascading its mappings). Locally-originated events that were merely pushed through this
  connection are kept (only their mapping goes).

Reconnecting the same Google account reuses `find_connection_by_account`, which already finds the
soft-disconnected row and refreshes its token (and nulls `sync_token`). Because the mappings were
never dropped, the next sync re-links each imported event to its existing Google copy by
`external_uid` instead of creating duplicates. On reconnect the row's `disconnected_at` is cleared.

A soft-disconnected connection has no usable token, so it is excluded from any sync attempt
(`sync_connection` raises `ReconnectRequiredError` if asked to sync one — defense in depth; the
router already blocks it by surfacing it as "reconnect required"). It still appears in
`GET /sync/connections` with `disconnected_at` set, which the frontend renders as a reconnectable
entry.

**Schema.** One migration adds `calendar_connections.push_existing`
(`Boolean NOT NULL DEFAULT false`) and `calendar_connections.disconnected_at`
(`timestamptz NULL`). Existing connections default to `push_existing=false` and a null
`disconnected_at` (connected). Downgrade drops both columns.

**API shapes.**
- `ConnectStartIn { push_existing: bool = False }` on `POST /sync/google/connect`; the flag is
  encoded into the OAuth state (`issue_state`/`verify_state` gain an optional payload) so the
  callback restores it without trusting a query param.
- `ConnectionOut` gains `disconnected_at: datetime | None`.
- `DELETE /sync/connections/{id}` gains `remove_events: bool = False` (query param, validated by
  FastAPI).

**Security.** `push_existing` is a boolean carried inside the signed state, so a tampered callback
can't flip it. `remove_events` is a typed query param. The "from another connection" check and the
disconnect event-deletion both run strictly through the authenticated user's own connections and
events; no cross-user reach. Clearing the refresh token on soft-disconnect removes the live
credential while keeping the non-secret `external_uid` links.

**Frontend.** The connect button opens a small confirm asking "Copy your existing events to
Google?" (default No), and passes `push_existing` to `useConnectGoogle`. The disconnect dialog
offers two choices — "Keep imported events" (default) and "Remove imported events" — and passes
`remove_events` to `useDisconnect`. A connection with `disconnected_at` set renders as
"Disconnected" with a Reconnect button (reusing the existing connect flow).

**Tests.**
- `test_sync_outbound.py`: with `push_existing=false`, an unmapped local event is not pushed while
  a mapped edit still is; with `push_existing=true`, the unmapped event is pushed. An event
  imported through another connection is never pushed through this one (two-connection scenario),
  while an edit of *this* connection's own import still pushes back.
- `test_calendar_connect.py` / `test_sync_inbound.py`: soft-disconnect keeps events and mappings;
  remove-events deletes the imported events and the connection; a disconnect→reconnect of the same
  account re-links an imported event (its mapping survives, so a following sync updates in place
  rather than creating a duplicate).

## 2.5 One bad event shouldn't stop a sync

**Problem recap.** Both outbound push helpers already call `result.skip(ref, reason)` on a
provider failure — but then immediately `raise SyncError(...)`. That exception unwinds to
`sync_connection`, which rolls the whole transaction back, discarding the inbound pass that
already reconciled real changes pulled from Google. So one event Google refuses to accept (a
malformed field, a transient 5xx, an event the API won't write) throws away everything the sync
just pulled, and the cursor never advances. The UI only ever sees "Sync failed" (the 502), or at
best "failed to push event" with no event named. 2.2 already made `NotOrganizerError` a
skip-and-continue; this task extends the same treatment to every non-credential push failure and
makes the recorded reason name the event.

**What aborts vs what skips.** The rule is: a *credential* problem aborts the run; a *single
event* problem skips that event and the run keeps going.
- Abort (unchanged): `TokenRevokedError` and the decrypt failure both raise
  `ReconnectRequiredError`, roll back, and flag the connection `reconnect_required`. A dead
  credential can't be worked around by skipping one event, and every remaining write would fail
  the same way.
- Abort (unchanged): the inbound fetch failing (`_pull` → `SyncError`) still aborts. If we can't
  read the change set we have nothing coherent to commit, and the cursor must not advance.
- Skip (changed): a `ProviderError` (anything that isn't a `TokenRevokedError`) from
  `upsert_event` or `delete_event` is now recorded with `result.skip(...)` and the loop
  `continue`s to the next event, exactly as `NotOrganizerError` already does. The mapping's
  watermark is left untouched (no partial write recorded), so the next sync retries that event.
  The rest of the push, and the already-reconciled inbound pass, commit normally.

Because `TokenRevokedError` subclasses `ProviderError`, the `except TokenRevokedError` clause
stays *above* the generic `except ProviderError` clause in both helpers, so credential failures
keep aborting while everything else skips.

**Naming the event.** `result.skip(ref, reason)` records `(ref, reason)` into `errors[]`, which
surfaces through `DirectionSummary.errors[] {ref, reason}` with no schema change. Today an
outbound skip's `ref` is the event's UUID (`str(event.id)`) — useless to a user. This task sets
`ref` to the event's title for upserts, so the summary can say which event failed. A delete
tombstone has no local event to read a title from (the row is gone), so it keeps the external uid
as its `ref` with a clear reason. Titles are untrusted (they can come from a Google invite), so
they're clamped to a sane length before going into the reason and rendered as text (never HTML)
in the UI. The reason stays generic about the *cause* ("couldn't be saved to the calendar")
rather than echoing provider internals, consistent with the existing "don't leak provider
details" logging.

**Frontend — show the per-event errors.** `summarize` already prints `(N skipped)` counts, but
the review's complaint is that no event is *named*. `ConnectionsManager` now renders
`errors[]` for each direction under the summary line: a short list of `ref — reason` entries, so
"Dinner with Alex — couldn't be saved to the calendar" appears instead of a bare count. The list
is screen-reader friendly (`role="status"`), capped visually so a pathological run doesn't flood
the panel, and reuses the muted styling the existing summary uses. Inbound skips (e.g. a
last-writer-wins "kept local") already flow through the same `errors[]`, so they render too; that
is a strict improvement in visibility, not a regression.

**Why skip instead of all-or-nothing.** The sync is last-writer-wins and idempotent per event: a
skipped push is simply retried next run once the event or the provider state changes. Rolling the
whole run back for one bad event is strictly worse — it loses good inbound data and re-does work
every time, while never making progress past the offending event. Keeping the cursor advancing on
the inbound side (which a successful commit now does even when some outbound events were skipped)
means the next sync starts from where this one left off.

**Tests.** `test_sync_trigger.py`:
- With outbound on and a provider whose `upsert_event` raises `ProviderError` for one event but
  succeeds for another, the run returns 200, the good event is pushed/created, the bad one lands
  in `outbound.errors` with its title and a reason, and the inbound-pulled event is still created
  (not rolled back). The connection records `ok` and the cursor advances.
- A `ProviderError` from `delete_event` is likewise recorded as a skip, names the external ref,
  and doesn't abort the run.
- A `TokenRevokedError` from a push still aborts: 409, `reconnect_required`, inbound rolled back,
  cursor unadvanced (guards the credential-vs-event distinction).

## 2.7 Ignore declined events

**Problem recap.** `_parse_event` maps a Google item to an `ExternalEvent` by status (confirmed
vs cancelled) and never looks at the authenticated user's own attendance. So an event the user
has **declined** is still imported and still counts toward their load, which is backwards: a
declined event is one the user won't attend. On the inbound path a declined event should behave
exactly like a cancelled/deleted one — not imported if new, removed if it was imported before
the user declined.

**Where the signal lives.** In a Google event resource, the attendees array carries one entry
per invitee; the authenticated calendar owner's entry is flagged `self: true` and its
`responseStatus` is one of `needsAction` / `declined` / `tentative` / `accepted`. An event with
no attendees (a personal event the user created for themselves) has no `self` entry and is never
treated as declined. The attendees array is untrusted provider data, so the check trusts only an
explicit `self == true` entry whose `responseStatus == "declined"` and defaults to "not
declined" when the node is missing or malformed — the same fail-safe posture as the 2.2
organizer guard.

**Decision — declined maps to deleted.** Rather than add a new reconcile branch, `_parse_event`
sets `deleted=True` when the user's own attendee status is `declined`. A declined event then
flows through the existing, already-tested delete path in `_reconcile_inbound`
(`_handle_external_delete`): if it was never imported it's a no-op; if it was imported earlier
(the user accepted, then later declined) its local event and mapping are removed. This reuses one
code path and keeps the engine untouched. The declined detection runs before the start/end parse,
and a declined item (like a cancelled one) is emitted with the epoch placeholder start/end — the
delete path never reads them. A declined **instance override** of a recurring series
(`recurringEventId` present) is likewise marked deleted, so it reaches
`_reconcile_instance_override`'s cancelled-occurrence branch and becomes an EXDATE on the series,
matching how a cancelled occurrence is handled.

**The `transparency: transparent` ("free") question — decision: free events still count.**
Capaveo forecasts the demand an upcoming stretch places on the user. `transparency:
"transparent"` only means the event won't *block* the user's availability in Google's
free/busy view; it says nothing about whether the event costs the user time, energy or money. A
"free"-marked dinner or a long-but-flexible commitment is still real load the user may want to
see in the forecast. Dropping free events would silently hide that load and the reason wouldn't
be obvious in the UI. Time is derived from duration regardless, and energy/money on imported
events are user-estimated (imports arrive with no costs), so a free event that genuinely costs
nothing can simply be left at zero energy/money. So Capaveo imports free events like any other
and does **not** filter on `transparency`. Only the explicit, unambiguous "I won't be there"
signal — a declined response — removes an event. This keeps the rule narrow and the behaviour
predictable; absolute free/busy semantics can revisit later if a real need appears.

**Scope.** Inbound only. Outbound is unaffected: Capaveo doesn't model attendees or set its own
response status, and a declined event is never created locally, so there's nothing to push. No
schema change, no new field on `ExternalEvent` (the decision is resolved entirely inside
`_parse_event`).

**Tests.** `test_google_provider.py`: an item whose `self` attendee is `declined` parses with
`deleted=True`; an item whose `self` attendee is `accepted` (or `needsAction`/`tentative`) parses
normally (`deleted=False`); an item with no attendees parses normally; an item where another
attendee declined but the `self` one accepted parses normally; a declined **instance override**
keeps its `recurring_event_uid`/`original_start` and is `deleted=True`; a `transparency:
transparent` event is imported unchanged (not filtered). `test_sync_inbound.py`: a declined new
event imports nothing (no-op); an event imported while accepted is removed on a later sync that
reports it declined.

## 5.2 Default costs per tag

Tags gain nullable `default_energy` (signed, −5..+5) and `default_money` (non-negative) columns
(one Alembic migration; existing tags are unaffected), exposed on `TagCreate`/`TagUpdate`/`TagOut`
and validated with the same bounds as event costs. A shared `services/tag_defaults.apply_tag_defaults`
seeds an event's costs after its explicit costs and tags are set: for each resource the user did
*not* estimate, it fills in the **sum** of that resource's defaults across the event's tags (energy
clamped back to −5..+5), so a resource the user typed always wins and two tagged defaults add up.
It is called from both `create_event` and inbound sync's `_create_from_external`, so a tagged
event seeds costs the same way however it arrives — today synced events carry no tags, so this is a
no-op for them until sync starts tagging. The frontend lets the user set the defaults per tag in
`TagManager` and, as a convenience, `EventModal` pre-fills an empty energy/money field when a tag
with defaults is selected (the backend still applies them on save regardless).

## 5.4 Sustainable weekly energy level

A nullable `users.sustainable_weekly_energy` (`NUMERIC(12,2)`, one Alembic migration; existing
users keep null) is set and cleared through `PATCH /auth/me` — now a partial update that uses
`model_fields_set`, so an explicit `null` clears the target while an omitted field leaves it (and
the time zone) unchanged — and exposed on `/auth/me`. In the forecast's energy assessment the
precedence is: an energy budget for the granularity wins (`basis: "budget"`); failing that, the
sustainable level if set (`basis: "sustainable"`, "heavy" at or above it, "manageable" below,
restorative kept for negative energy); failing that, the recent-average baseline as before. The
level is weekly, so it is scaled to the period before comparing: a day uses ÷7, a week uses it
as-is, and a month uses ×(days-in-that-month ÷ 7), which preserves the weekly rate across
granularities. The frontend adds a Settings control to set/clear it and the forecast panel labels
the anchor "Sustainable" (vs "Budget"/"Recent average").

## 6.3 CSV as a full backup

The export is one downloadable file (`GET /events/export.csv`), so the backup stays one file:
the events CSV as before, then two more sections appended, each introduced by a marker line and
its own header row. A blank line separates sections.

```
id,title,description,start_at,end_at,all_day,tz,rrule,exdates,duration_hours,energy_estimated,energy_actual,money_estimated,money_actual,tags
<event rows>

# TAGS
name,color,kind,default_energy,default_money
<tag rows>

# BUDGETS
resource_key,granularity,limit_amount,tag
<budget rows>
```

**Events section.** Two new columns over the old format:

- `id` — the event's UUID, written first. Makes re-import idempotent: a row whose `id` matches an
  event the importing user already owns updates that event in place (title, times, costs, tags,
  exdates, …) instead of creating a duplicate. A blank or unknown `id` creates a new event, so a
  backup taken on one account still imports cleanly onto another. The id is validated as a UUID;
  junk in the cell is treated as "no id" (create), never an error.
- `exdates` — the event's stored `exdates` string (comma-separated UTC ISO instants), so a
  recurring series' cancelled occurrences survive a round trip. It is a single CSV cell, so the
  internal commas are quoted by the CSV writer; no extra encoding. Escaped as a formula-injection
  guard like the other free-text cells, and unescaped on import.

**Tags section.** Tags were exported by name only, so kind, colour and per-tag default costs were
lost. The `# TAGS` section carries them. On import each tag is matched by name for the importing
user: a missing tag is created with its colour, kind and defaults; an existing tag is left as it
is (import never overwrites tags the user already tuned). Event rows and budget rows still
reference tags by name, and importing the tags section first means a referenced tag already
carries its metadata by the time events and budgets are read.

**Budgets section.** The `# BUDGETS` section carries `resource_key, granularity, limit_amount,
tag` (the tag name, or blank for a global budget). Import is idempotent on the budget's unique
scope (`user_id, resource, granularity, tag`): an existing budget for that scope has its limit
updated, otherwise one is created. A budget naming a tag that doesn't exist (and isn't in the
file) is skipped with a reason.

**Order and safety.** Import parses tags, then events, then budgets, so references resolve. Every
section is still untrusted input: each row is validated independently and a bad row is skipped
with a reason (it never aborts the file), free-text cells keep the formula-injection escape, and
the existing byte/row size caps apply to the whole file. Round trip is the key guarantee —
export then import onto the same account leaves the state unchanged and creates no duplicates.
