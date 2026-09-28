# Capaveo V2 — Design

## Guiding constraints

- Build on V1's architecture; don't rearchitect. Thin routers, logic in `services/`, user-scoped
  queries in `repositories/`, Pydantic v2 schemas, SQLAlchemy 2.0 typed models.
- Every new query path filters by `user_id`. Isolation is enforced at the repository/query layer,
  matching V1's `list_events` / `_get_owned_*` pattern.
- Each feature lands as a working, demoable increment with tests, per the project process rule.
- Reuse the existing occurrence-expansion pipeline (`expand_event_occurrences`) — no feature
  re-expands events on its own.

---

## 1. Rolling / cumulative load

Pure compute on top of existing aggregation. No schema change.

- **Service:** add `rolling_totals(buckets, window)` to `services/aggregation.py`. It takes the
  already-computed per-period `AggregateBucket` list (sorted by period) and produces, per bucket, a
  running total over the trailing `window` buckets for each resource. Sign preserved for energy.
- **Schema:** extend `AggregateBucket` with an optional `rolling: ResourceTotals | None` field
  (null when no rolling window requested), keeping the existing shape backward-compatible.
- **Router:** `routers/aggregates.py` gains an optional `rolling_window: int | None` query param.
  When present, the handler computes per-period buckets then layers rolling totals on top.
- **Windowing note:** rolling sums over *bucket* counts (trailing N buckets at the chosen
  granularity), which keeps the math granularity-agnostic and avoids re-expansion.
- **Frontend:** `LoadView` adds a Recharts `Line`/`Area` series bound to `bucket.rolling[resource]`,
  overlaid on the existing bars. A control to pick the window (off / 7 / 30).

---

## 2. Budgets + overload alerts

New table, new router/service, new UI screen — the largest piece.

### Model — `models/budget.py`
```
Budget:
  id: UUID (PK)
  user_id: UUID (FK users.id, CASCADE, indexed)
  resource_type_id: int (FK resource_types.id)
  granularity: str  # day|week|month|year
  limit_amount: Numeric(12,2)  # >= 0
  tag_id: UUID | None (FK tags.id, CASCADE)  # optional per-tag scope
  created_at / updated_at
  __table_args__: CheckConstraint(limit_amount >= 0),
                  UniqueConstraint(user_id, resource_type_id, granularity, tag_id)
```
`tag_id` CASCADE on tag delete satisfies AC 2.8 (budget removed with its tag).

### Schema — `schemas/budget.py`
`BudgetCreate` / `BudgetUpdate` (resource_key, granularity Literal, limit_amount ≥ 0,
optional tag_id), `BudgetOut`. Validation mirrors event/tag input handling.

### Repository — `repositories/budgets.py`
`list_budgets(db, user_id)`, `get_budget(db, user_id, id)` — always user-scoped, 404 for others'
rows, never leaking existence (same pattern as `get_event`).

### Service — `services/budgets.py`
`evaluate_breaches(buckets, budgets)` compares aggregate buckets (per-period, and per-tag when the
budget is tag-scoped) against limits and returns breach markers `{period, resource, limit, actual,
overage}`. Tag-scoped budgets read from `bucket.by_tag`; global budgets from `bucket.totals`.

### Router — `routers/budgets.py` (prefix `/budgets`)
CRUD mirroring `routers/tags.py`: GET (list), POST (create, 409 on unique clash), PUT/{id},
DELETE/{id} (204). All via `get_current_user` + owned-budget helper. Validation errors → 400.

### Breach surfacing
Extend the aggregates response (or a dedicated `/aggregates/breaches`) so the load view and calendar
can mark breached periods. Simplest: `AggregateBucket.breaches: list[BreachMarker] | None` populated
when the request includes budget evaluation. Keeps one round-trip for the dashboard.

### Frontend
- `BudgetManager.tsx` — CRUD UI mirroring `TagManager`.
- `lib/budgets.ts` — TanStack Query hooks (`useBudgets`, create/update/delete with invalidation of
  `["budgets"]`, `["aggregates"]`).
- `LoadView` — threshold `ReferenceLine` per active budget; breached bars flagged (border/badge).
- `CalendarView` — breach badge on breached day/period cells.

### Migration
New Alembic revision (down_revision = the V1 baseline `7c534e138c36`): create `budgets` with
indexes, check, unique, and the tag/user CASCADE FKs. Reversible `downgrade()` drops it.

---

## 3. Absolute color thresholds

Frontend-led, keyed off budgets. No schema change if thresholds come from budgets; one optional
per-user fallback setting otherwise.

- **`lib/intensity.ts`:** add an `absolute` scaling mode. `intensityColor` gains a variant that
  scales `value / limit` (clamped) instead of `value / maxAbs(view)`. Existing relative functions
  stay the default and untouched (AC 3.5).
- **Anchor source:** when a budget exists for the resource/granularity, use its `limit_amount` as
  the full-intensity anchor (AC 3.2). No budget → fall back to relative mode or a per-user threshold
  (AC 3.3), no error.
- **UI:** a relative/absolute toggle in `CalendarView`/`LoadView`; legend text reflects the mode.
- **Optional per-user thresholds:** if we want thresholds independent of budgets, add a tiny
  `user_settings` (or reuse budgets). Prefer deriving from budgets first to avoid a new table.

---

## 4. Estimated-vs-actual variance

Activates the dormant `actual_amount`. No schema change.

- **Service:** in `services/aggregation.py`, `_add_occurrence` currently sums estimated only. Add a
  parallel actuals accumulation that only counts a resource when `actual_amount is not None`
  (AC 4.2 — absent, not zero). Track an actuals total plus presence, so variance isn't skewed by
  unlogged occurrences.
- **Schema:** extend `ResourceTotals` (or add `ActualTotals` + `variance`) so each bucket/tag
  carries estimated, actual, and variance. Keep `time` derived-only with no actual (AC 4.5).
- **Frontend:** estimated-vs-actual overlay in `LoadView`; a variance column in `TagBreakdown`.

> Note: extending `ResourceTotals` touches the hardcoded `time/energy/money` fields. Keep the change
> minimal (add fields) rather than generalizing the resource set — resource generalization is not V2
> scope.

---

## 5. CSV import

Symmetric with `services/csv_export.py`; reuse `CSV_HEADERS`.

- **Service:** `services/csv_import.py` — `parse_csv(text)` validates headers against `CSV_HEADERS`,
  then per row builds an `EventCreate`-equivalent payload and runs the same validation as event
  creation (end ≥ start, valid rrule via `validate_rrule`, money ≥ 0). Rows are validated
  independently; a bad row is skipped with a reason, never partially imported (AC 5.4).
- **Tags:** match existing user tags by name, create missing ones (user-scoped), reusing
  `_resolve_tags`-style logic.
- **Router:** `POST /events/import.csv` (multipart upload) on the events router, declared before
  `/{event_id}` like the other static paths. Returns an import summary `{imported, skipped,
  errors: [{row, reason}]}` (AC 5.5).
- **Security (flagged):** uploaded content is untrusted. Enforce a max file size and max row count,
  validate/sanitize every field, never `eval`/interpolate. `duration_hours` is informational;
  start/end define the event (AC 5.6).

---

## 6. Production hardening

- **`config.py`:** add `environment: str = "dev"` and `cookie_secure: bool | None = None`
  (defaults to secure outside dev). Cookie `secure` in `_set_auth_cookie` reads from settings
  instead of the hardcoded `False` (AC 6.1).
- **Startup check:** on app startup, if `environment != "dev"` and `jwt_secret ==
  "dev-only-change-me"`, refuse to start or emit a hard error (AC 6.2). Add to `main.py` startup.
- **SameSite:** keep `lax` (compatible with the credentialed SPA calls, AC 6.3); document the
  cross-site consideration if the SPA is ever served from a different origin.
- **No secret logging** (AC 6.4) — reference env keys by name only.

---

## Cross-cutting

- **Migrations:** only budgets (feature 2) needs a new revision; all others are compute/schema-field
  additions on existing tables (Pydantic-only, no DB change). Keep the budgets migration isolated and
  reversible.
- **Testing:** pytest + httpx for each backend service/endpoint; Vitest + RTL for each frontend
  piece. Tests written with each task, not after.
- **Backward compatibility:** all new response fields are optional/nullable so existing V1 frontend
  paths keep working during the rollout.
