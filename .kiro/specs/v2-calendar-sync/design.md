# Capaveo V2 — Calendar Sync Design

## Guiding constraints

- Build on V1's architecture; don't rearchitect. Thin routers, logic in `services/`, user-scoped
  queries in `repositories/`, Pydantic v2 schemas, SQLAlchemy 2.0 typed models.
- Every new query path filters by `user_id`, enforced at the repository/query layer, matching the
  existing `list_events` / `_get_owned_event` pattern (404, never 403, for another user's row).
- Reuse the existing recurrence representation (`services/recurrence.py`: `validate_rrule`,
  `parse_exdates`, `serialize_exdates`, `_as_utc`). External RRULE/EXDATE round-trips through it.
- A **provider abstraction** isolates Google specifics so Microsoft/Apple slot in later without
  touching the sync engine.
- Each task lands as a working, demoable increment with tests, per the project process rule.

Security is the dominant design concern here: this feature stores third-party credentials and pulls
untrusted external data. Those constraints are called out inline and consolidated in §7.

---

## 1. Data model

Two new tables. Both are `user_id`-scoped and registered in `app/models/__init__.py`.

### `models/calendar_connection.py` — `CalendarConnection`
```
CalendarConnection:
  id: UUID (PK)
  user_id: UUID (FK users.id, CASCADE, indexed)
  provider: str(32)                 # "google" (future: "microsoft", "apple")
  external_account: str(320)        # google account email / subject
  calendar_id: str(255)             # selected external calendar id
  encrypted_refresh_token: bytes    # Fernet-encrypted; NEVER plaintext, NEVER logged
  sync_token: str | None            # Google nextSyncToken for incremental pulls
  last_synced_at: datetime | None
  created_at / updated_at
  __table_args__: UniqueConstraint(user_id, provider, external_account, calendar_id)
```
- Refresh token stored as ciphertext bytes (`LargeBinary`). Access tokens are short-lived and are
  fetched on demand from the refresh token — never persisted.
- `sync_token` advances only after a fully processed run (Req 5.3).

### `models/synced_event.py` — `SyncedEvent`
Mapping between a Capaveo `Event` and its external counterpart.
```
SyncedEvent:
  id: UUID (PK)
  connection_id: UUID (FK calendar_connections.id, CASCADE, indexed)
  event_id: UUID (FK events.id, CASCADE, indexed)
  external_uid: str(1024)           # provider event id
  external_updated_at: datetime | None   # last-updated seen on the external side
  local_updated_at: datetime | None      # Event.updated_at seen at last sync
  origin: str(16)                   # "local" | "external" (who created it)
  created_at / updated_at
  __table_args__: UniqueConstraint(connection_id, external_uid)
```
- `(connection_id, external_uid)` unique prevents inbound duplication (Req 2.3).
- `external_updated_at` + `local_updated_at` are the last-sync watermarks driving last-writer-wins
  (Req 4.3): compare each side's *current* updated timestamp against its stored watermark to decide
  which side(s) changed.
- CASCADE from both `connection_id` and `event_id` means disconnecting (Req 1.5) or deleting an event
  cleans up mappings automatically.

> User scoping note: `SyncedEvent` reaches the user via `connection.user_id` and `event.user_id`;
> repositories always join/filter through the owning connection, never by `external_uid` alone.

### Migration
One Alembic revision (down_revision = current head — verify with `alembic heads`, likely the budgets
revision `bbbffd96176c`) creating both tables with FKs/indexes/unique constraints and a reversible
`downgrade()`. Register models in `models/__init__.py` **before** autogenerate.

---

## 2. Token encryption

New module `app/services/crypto.py`:
- `encrypt_token(plaintext: str) -> bytes` / `decrypt_token(ciphertext: bytes) -> str` using
  **Fernet** (AES-128-CBC + HMAC, from the `cryptography` package — well-known, maintained).
- Key from `settings.sync_token_encryption_key` (a urlsafe base64 32-byte Fernet key). In non-dev,
  `check_production_secrets()` in `main.py` is extended to refuse boot if the key is unset or the dev
  default (Req 6.1).
- Never logs plaintext or key. Decrypt only at the moment of an outbound Google call.

Dependency: `cryptography` (pinned). This is the one new hard dependency beyond `httpx`.

---

## 3. Provider abstraction

`app/services/providers/base.py` defines a small protocol so the sync engine is provider-agnostic:
```
class CalendarProvider(Protocol):
    def exchange_code(self, code, redirect_uri) -> OAuthResult          # refresh token + account
    def list_changes(self, *, refresh_token, calendar_id, sync_token)   # -> (changes, next_token)
    def upsert_event(self, *, refresh_token, calendar_id, external_uid, event) -> str  # ext id
    def delete_event(self, *, refresh_token, calendar_id, external_uid) -> None
```
`app/services/providers/google.py` implements it with `httpx` against Google's OAuth token endpoint
and Calendar API v3:
- Auth-code exchange and refresh-token → access-token refresh (Req 1.1).
- `events.list` with `syncToken` for incremental pulls; on `410 Gone` (token expired) fall back to a
  bounded `timeMin/timeMax` full fetch and reset the token (Req 2.1).
- `events.insert/update/delete` for outbound (Req 3.x).
- Maps Google's `recurrence[]` (RRULE/EXDATE lines) ↔ Capaveo's `rrule`/`exdates` via
  `services/recurrence.py`.
- Host allowlist (`accounts.google.com`, `oauth2.googleapis.com`, `www.googleapis.com`); TLS verify
  always on (Req 6.3).

`DTO` dataclass for a normalized external event (title, description, start/end, all_day, tz, rrule,
exdates, external_uid, external_updated_at) keeps provider specifics out of the engine.

---

## 4. Sync engine

`app/services/sync.py` — provider-agnostic orchestration, module-level functions taking `db: Session`.
Defines a local `SyncError(Exception)` mapped to HTTP 502/400 by the router.

- `sync_connection(db, user_id, connection) -> SyncSummary` runs, in order:
  1. **Inbound** (`_pull`): `provider.list_changes(...)`; for each change, validate untrusted fields
     (`validate_rrule`, length clamps), then upsert/delete the mapped `Event` (Req 2.2–2.5). Skips
     bad items with a recorded reason.
  2. **Outbound** (`_push`): for locally originated events mapped to the connection (and unmapped
     local events flagged for this connection), `provider.upsert_event(...)`; deleted locals →
     `provider.delete_event(...)` (Req 3.x).
  3. **Conflict resolution** happens per mapped event during the pass: compare current
     `event.updated_at` vs `synced.local_updated_at` (did local change?) and current
     `external_updated_at` vs `synced.external_updated_at` (did external change?). If both changed,
     the newer wins wholesale (Req 4.1); equal → external wins (Req 4.4); delete-vs-edit → edit
     survives (Req 4.5). All timestamps compared via `_as_utc` (Req 4.2).
  4. Advance `connection.sync_token` and `last_synced_at` **only** after the whole run succeeds
     (Req 5.2, 5.3).
- `SyncSummary` (dataclass) carries per-direction counts + skip reasons.

Repositories: `app/repositories/calendar.py` — `list_connections(db, user_id)`,
`get_connection(db, user_id, id)` (user-scoped, 404 for others), `get_synced_event(db, connection_id,
external_uid)`, plus mapping create/update helpers. Reads live here; writes (create/commit) stay in
the service, matching the events pattern.

---

## 5. Schemas

`app/schemas/calendar_sync.py` (Pydantic v2, `ConfigDict(from_attributes=True)` for outputs):
- `ConnectionOut` — id, provider, external_account, calendar_id, last_synced_at. **No token fields.**
- `ConnectStartOut` — the Google authorization URL the frontend redirects to.
- `OAuthCallbackIn` — `code`, `state` (validated).
- `SyncSummaryOut` — per-direction `{created, updated, deleted, skipped, errors:[{ref, reason}]}`.

Outputs deliberately exclude every secret (Req 6.2).

---

## 6. Router

`app/routers/calendar_sync.py` (prefix `/sync`, `tags=["sync"]`), thin handlers, all behind
`get_current_user`, owned-connection helper mirroring `_get_owned_event`:
- `GET  /sync/connections` — list the user's connections.
- `POST /sync/google/connect` — begin OAuth; returns the auth URL and stashes a signed/opaque `state`
  bound to the user (Req 1.3).
- `GET  /sync/google/callback` — exchange code, persist encrypted token + connection (Req 1.4).
- `DELETE /sync/connections/{id}` — disconnect; deletes tokens + mappings (Req 1.5), 204.
- `POST /sync/connections/{id}/sync` — run a manual sync, return `SyncSummaryOut` (Req 5.1).

`SyncError` → 502 (upstream) or 400 (bad input); wired in `main.py` via `app.include_router(
calendar_sync.router)`.

State handling: `state` is an HMAC of `user_id` + nonce using the existing `jwt_secret` (or a signed
short-lived token), verified on callback — no new table needed and CSRF-safe.

---

## 7. Security (consolidated — flagged)

- **Refresh tokens encrypted at rest** (Fernet), decrypted only for the moment of an API call, never
  logged or returned. Access tokens never persisted. (Req 1.2, 6.1, 6.2)
- **Client id/secret + encryption key** from env by key name; `.env.example` gets empty placeholders;
  `check_production_secrets()` extended to guard the encryption key in non-dev. (Req 1.6, 6.1, 6.5)
- **OAuth CSRF**: `state` validated on callback. (Req 1.3)
- **Untrusted external data**: every synced field validated/clamped; bad items skipped with a reason,
  never aborting the run or partially importing. (Req 2.4)
- **Egress safety**: Google host allowlist, TLS verify always on, no `verify=False`. (Req 6.3)
- **Dependencies**: add `httpx` (move from dev to runtime) and `cryptography`, both pinned exact,
  both well-known/maintained; commit `uv.lock`. (Req 6.4)
- **Isolation**: every connection/mapping query scoped by `user_id`; cross-user access is 404.
  (Req 1.7, 2.7, 3.5, 5.5)

---

## 8. Testing strategy

- pytest + httpx. The Google provider is exercised through a **faked transport** (httpx
  `MockTransport`) — no real network, no real credentials in tests.
- Crypto round-trip (`encrypt`/`decrypt`), and that ciphertext != plaintext and isn't logged.
- Inbound mapping: RRULE/EXDATE round-trip, bad-RRULE skipped-with-reason, delete tombstones.
- Outbound: create/update/delete external, no duplication on second run (idempotency, Req 5.4).
- Conflict: both-changed newer-wins, equal→external, delete-vs-edit→edit survives.
- Isolation: another user's connection is 404; sync trigger rejects non-owned connection.
- Startup guard trips when encryption key is a dev default in a non-dev environment.

---

## 9. Frontend (later slices)

Backend-first. Once the API is stable: a "Connections" settings screen (connect Google → redirect,
list connections, disconnect, "Sync now" button showing the summary), `lib/sync.ts` TanStack Query
hooks invalidating `["events"]`/`["occurrences"]`/`["aggregates"]` after a sync. RTL tests. Not part
of the foundation slice.

---

## Cross-cutting

- **Migrations:** one revision (both new tables), isolated and reversible.
- **Backward compatibility:** purely additive; no existing table or response changes. V1 paths
  untouched.
- **Deferred:** Microsoft/Apple providers, background/scheduled sync + webhooks, per-field merge —
  all explicitly out of scope (§ Out of scope in requirements).
