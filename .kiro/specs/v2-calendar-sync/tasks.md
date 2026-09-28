# Capaveo V2 — Calendar Sync Implementation Plan

Tasks are ordered by dependency and value. Each is a working, demoable increment wired into the app,
with tests written as part of the task (pytest + httpx). Run `rtk uv run pytest` and, at the end of
each feature, `uv run ruff format .` + `rtk uv run ruff check .`.

Sequencing rationale: foundation first (models, encrypted tokens, config, migration — de-risks
everything and touches the DB once), then the Google provider behind a fake transport (no network),
then inbound, then outbound, then conflict resolution, then the manual trigger endpoint that ties it
together, then the frontend. Google only; Microsoft/Apple reuse the provider abstraction later.

---

## 1. Foundation (models, crypto, config, migration) — do first

- [x] 1.1 Add settings to `config.py`: `google_client_id`, `google_client_secret`,
      `google_redirect_uri`, `sync_token_encryption_key` (all env-driven, empty/dev defaults).
      Update `.env.example` with empty placeholders (no real values).
      _Req 1.6, 6.1, 6.5_
- [x] 1.2 Extend `check_production_secrets()` in `main.py`: refuse to boot in non-dev when
      `sync_token_encryption_key` is unset or a dev default. Never log the value.
      _Req 6.1, 6.2_
- [x] 1.3 `services/crypto.py`: Fernet `encrypt_token`/`decrypt_token` keyed off settings. Add
      `cryptography==46.0.3` (pinned) to runtime deps; move `httpx` from dev to runtime deps. Commit
      `uv.lock`.
      _Req 1.2, 6.4_
- [x] 1.4 `models/calendar_connection.py` (`CalendarConnection`) and `models/synced_event.py`
      (`SyncedEvent`) per design §1, with FKs/indexes/unique constraints. Register both in
      `models/__init__.py`.
      _Req 1.4, 2.3, 4.3_
- [x] 1.5 Alembic revision `22ba93f1c134` (down_revision `bbbffd96176c`) creating both tables;
      reversible `downgrade()`. Migration round-trip verified.
      _Req 1.4, 2.3_
- [x] 1.6 Tests: crypto round-trip (ciphertext != plaintext, decrypt restores), startup guard trips on
      dev-default key in non-dev, models persist + unique constraints hold, cleanup on
      connection/event delete.
      _Req 1.2, 4.3, 6.1_

## 2. Google provider (behind a fake transport)

- [x] 2.1 `services/providers/base.py`: `CalendarProvider` protocol + normalized `ExternalEvent` DTO.
      _design §3_
- [x] 2.2 `services/providers/google.py`: OAuth code exchange + refresh-token→access-token via
      `httpx`; host allowlist; TLS verify on. Never log tokens.
      _Req 1.1, 6.3_
- [x] 2.3 Google Calendar API mapping: `events.list` (incremental via `syncToken`, 410→windowed full
      fetch), `events.insert/update/delete`; recurrence[] ↔ rrule/exdates via `services/recurrence.py`.
      _Req 2.1, 2.2, 3.2_
- [x] 2.4 Tests via httpx `MockTransport`: code exchange, token refresh, list incremental + 410
      fallback, RRULE/EXDATE round-trip, upsert/delete. No real network or credentials.
      _Req 2.1, 2.2, 3.2_

## 3. Connect / disconnect (OAuth endpoints)

- [x] 3.1 `schemas/calendar_sync.py`: `ConnectionOut` (no tokens), `ConnectStartOut`,
      `OAuthCallbackIn`, `SyncSummaryOut`.
      _Req 1.4, 6.2_
- [x] 3.2 `repositories/calendar.py`: user-scoped `list_connections`, `get_connection` (404 others),
      synced-event lookups + mapping helpers.
      _Req 1.7_
- [x] 3.3 `routers/calendar_sync.py`: `POST /sync/google/connect` (auth URL + signed JWT state bound
      to user), `GET /sync/google/callback` (validate state, exchange, persist encrypted token +
      connection), `GET /sync/connections`, `DELETE /sync/connections/{id}` (deletes tokens +
      mappings, 204). Register router in `main.py`.
      _Req 1.1, 1.3, 1.4, 1.5, 1.7_
- [x] 3.4 Tests: connect returns a Google URL; callback rejects bad/foreign state; token persisted
      encrypted (never returned); disconnect removes tokens + mappings; connection endpoints
      user-scoped (404 for others).
      _Req 1.2, 1.3, 1.5, 1.7_

## 4. Inbound sync (Google → Capaveo)

- [x] 4.1 `services/sync.py` `_pull`: map external changes to `Event` create/update; record
      `SyncedEvent` mapping; validate untrusted fields, skip-with-reason on bad data; imported events
      carry no costs. User-scoped.
      _Req 2.2, 2.3, 2.4, 2.6, 2.7_
- [x] 4.2 Handle external deletes/cancellations: remove the mapped local event + mapping.
      _Req 2.5_
- [x] 4.3 Tests: new external events created once, updates applied, bad RRULE skipped-with-reason,
      external delete removes local, second run with no changes = zero net (idempotent).
      _Req 2.2–2.5, 5.4_

## 5. Outbound sync (Capaveo → Google)

- [x] 5.1 `services/sync.py` `_push`: create/update external for local events mapped to the
      connection; map recurrence; record external id + watermark. User-scoped.
      _Req 3.1, 3.2, 3.4, 3.5_
- [x] 5.2 Local delete → external delete on next run. Required changing `SyncedEvent.event_id` to
      `ondelete=SET NULL` (nullable) so a deleted local event tombstones the mapping instead of
      cascading it away; migration `85756a54900c`.
      _Req 3.3_
- [x] 5.3 Tests: local event pushed once (no duplicate on rerun), update pushed, local delete removes
      external.
      _Req 3.1, 3.3, 3.4, 5.4_

## 6. Conflict resolution (last-writer-wins)

- [x] 6.1 In `sync_connection`, detect which side(s) changed via stored watermarks; both-changed →
      newer `updated_at` wins wholesale; equal → external wins; delete-vs-edit → edit survives. Compare
      in UTC.
      _Req 4.1, 4.2, 4.4, 4.5_
- [x] 6.2 Advance `sync_token` + `last_synced_at` only after a fully successful run; on mid-run failure
      roll back and leave the token unadvanced.
      _Req 5.2, 5.3_
- [x] 6.3 Tests: both-changed newer-wins (each direction), equal→external, delete-vs-edit→edit
      survives, token not advanced on simulated failure.
      _Req 4.1–4.5, 5.3_

## 7. Manual sync trigger

- [x] 7.1 `POST /sync/connections/{id}/sync`: run inbound+outbound for one owned connection, return
      `SyncSummaryOut` per direction. `SyncError` → 502. User-scoped.
      _Req 5.1, 5.5_
- [x] 7.2 Tests: summary counts correct, running twice with no changes reports zero net, non-owned
      connection is 404, upstream failure surfaces cleanly.
      _Req 5.1, 5.3, 5.4, 5.5_

## 8. Frontend (Connections settings screen)

- [x] 8.1 `ConnectionsManager` screen: connect Google (redirect), list connections, disconnect,
      "Sync now" showing the summary. `lib/sync.ts` TanStack Query hooks invalidating
      `["occurrences"]`, `["aggregates"]`, `["connections"]` after a sync. Wired into the dashboard.
      RTL tests.
      _Req 1.5, 5.1_

---

## Definition of done (per feature)

- Backend tests pass (`rtk uv run pytest`); frontend tests pass (Vitest) where applicable.
- `uv run ruff format .` and `rtk uv run ruff check .` clean.
- Additive only; existing V1/earlier-V2 paths still work.
- Every new query path scoped to the current user (404, not 403, for others' rows).
- No secret value logged or returned; tokens encrypted at rest.
- Feature is wired into the app — no orphaned code.
