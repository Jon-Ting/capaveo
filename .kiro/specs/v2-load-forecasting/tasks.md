# Capaveo V2 — Implementation Plan

Tasks are ordered by dependency and value. Each is a working, demoable increment wired into the app,
with tests written as part of the task (pytest + httpx backend, Vitest + RTL frontend). Run
`rtk uv run pytest` and, at the end of each feature, `uv run ruff format .` + `rtk uv run ruff check .`.

Sequencing rationale: hardening first (cheap, de-risks everything that follows), then the estimated
data-activation and rolling load (pure compute, no schema), then budgets (the one migration), then
absolute thresholds (keys off budgets), then CSV import (independent).

---

## 0. Production hardening (do first)

- [x] 0.1 Add `environment` and `cookie_secure` settings to `config.py`; drive `_set_auth_cookie`
      `secure` flag from settings instead of hardcoded `False`.
      _Req 6.1, 6.3_
- [x] 0.2 Add a startup guard in `main.py`: refuse to start (or hard-error) when `environment` is
      non-dev and `jwt_secret` is still the dev default. Never log the secret value.
      _Req 6.2, 6.4_
- [x] 0.3 Tests: cookie `secure` toggles with environment; startup guard trips on default secret in
      prod, passes in dev. Update `.env.example` with the new keys.
      _Req 6.1, 6.2_

## 1. Estimated-vs-actual variance (pure compute, no migration)

- [x] 1.1 Extend aggregation schemas: add actual + variance to `ResourceTotals` (or an `ActualTotals`
      + `variance` on `AggregateBucket`/`TagBreakdown`); keep `time` estimated-only, actual absent.
      _Req 4.3, 4.5_
- [x] 1.2 Update `_add_occurrence` / `aggregate` in `services/aggregation.py` to accumulate actuals
      only where `actual_amount is not None`, and compute variance per period and per tag.
      _Req 4.1, 4.2, 4.3_
- [x] 1.3 Backend tests: mixed logged/unlogged actuals, per-tag variance, absent-not-zero behavior.
      _Req 4.2, 4.3_
- [x] 1.4 Frontend: estimated-vs-actual overlay in `LoadView`; variance column in `TagBreakdown`;
      extend `lib/types.ts`. RTL tests for both.
      _Req 4.4_

## 2. Rolling / cumulative load (pure compute, no migration)

- [x] 2.1 Add `rolling: ResourceTotals | None` to `AggregateBucket`; add `rolling_totals(buckets,
      window)` to `services/aggregation.py` (trailing-N-buckets, sign preserved for energy).
      _Req 1.1, 1.2, 1.4_ — implemented as `apply_rolling`.
- [x] 2.2 Add optional `rolling_window: int | None` query param to `routers/aggregates.py`; layer
      rolling totals onto per-period buckets when present. Keep response backward-compatible.
      _Req 1.1, 1.3, 1.6_
- [x] 2.3 Backend tests: rolling sums across day/week, recurring events + EXDATE reflected, signed
      energy, user-scoping.
      _Req 1.2, 1.3, 1.4, 1.6_
- [x] 2.4 Frontend: rolling line/area series overlaid on `LoadView` bars + window control (off/3/7);
      extend `lib/aggregates.ts` hook. RTL test.
      _Req 1.5_

## 3. Budgets + overload alerts (the one migration)

- [x] 3.1 `models/budget.py`: Budget model (user_id, resource_type_id, granularity, limit_amount,
      optional tag_id CASCADE, check limit ≥ 0, unique constraint). Wire into `models/__init__.py`.
      _Req 2.1, 2.5, 2.8_ — unique enforced via two partial indexes (global vs tag-scoped) because
      Postgres treats NULL tag_id as distinct in a plain UNIQUE.
- [x] 3.2 Alembic revision (down_revision `7c534e138c36`) creating `budgets` with indexes/check/
      unique/FKs; reversible downgrade. Run migration locally.
      _Req 2.1, 2.8_ — revision `bbbffd96176c`; verified downgrade+upgrade round-trip.
- [x] 3.3 `schemas/budget.py` (BudgetCreate/Update/Out) + `repositories/budgets.py` (user-scoped
      list/get, 404 for others' rows).
      _Req 2.1, 2.4, 2.5_
- [x] 3.4 `services/budgets.py`: `evaluate_breaches(buckets, budgets)` for global and tag-scoped
      budgets, returning {period, resource, limit, actual, overage}.
      _Req 2.2, 2.3_
- [x] 3.5 `routers/budgets.py`: CRUD mirroring tags (409 on unique clash, 400 on validation, 204 on
      delete), all user-scoped. Register in `main.py`.
      _Req 2.1, 2.4, 2.5_
- [x] 3.6 Surface breaches: add optional `breaches` to the aggregates response via
      `include_breaches` (evaluate when budgets exist) so one dashboard round-trip carries them.
      _Req 2.3, 2.6_
- [x] 3.7 Backend tests: budget CRUD + isolation, unique clash, tag-scoped vs global breach detection,
      cascade on tag delete.
      _Req 2.1–2.5, 2.8_
- [x] 3.8 Frontend: `BudgetManager.tsx` (CRUD, mirrors TagManager) + `lib/budgets.ts` hooks;
      threshold `ReferenceLine` and breach flags in `LoadView`; breach badge in `CalendarView`.
      RTL tests.
      _Req 2.6, 2.7_

## 4. Absolute color thresholds (keys off budgets)

- [x] 4.1 Add an absolute scaling mode to `lib/intensity.ts` (`scalingAnchor` picks budget limit vs
      view max); keep relative the untouched default.
      _Req 3.1, 3.5_
- [x] 4.2 Anchor absolute mode off the matching budget limit; fall back to view max when no budget
      exists (no error).
      _Req 3.2, 3.3_
- [x] 4.3 Relative/absolute toggle in `LoadView`; legend reflects active mode.
      _Req 3.4_ — added to LoadView (calendar keeps relative day-cell coloring + breach borders).
- [x] 4.4 Vitest for `intensity.ts` (relative unchanged, absolute scales to limit, graceful
      fallback); RTL for the toggle + legend.
      _Req 3.1–3.5_

## 5. CSV import (independent)

- [x] 5.1 `services/csv_import.py`: `import_events_from_csv(text)` validating headers against
      `CSV_HEADERS`, per-row validation reusing event-creation rules (end ≥ start, valid rrule,
      money ≥ 0), independent rows, skip-with-reason, no partial row import. Enforce max size + rows.
      _Req 5.1, 5.2, 5.4, 5.6_
- [x] 5.2 Tag matching: match user tags by name, create missing (user-scoped).
      _Req 5.3, 5.7_
- [x] 5.3 `POST /events/import.csv` (multipart), declared before `/{event_id}`; returns
      {imported, skipped, errors:[{row, reason}]}.
      _Req 5.2, 5.5, 5.7_
- [x] 5.4 Backend tests: happy path round-trips an exported file, malformed rows skipped with
      reasons, oversized rejected, tags created/matched, user-scoping.
      _Req 5.1–5.5, 5.7_
- [x] 5.5 Frontend: import UI (`EventImport`, file picker + summary display); `lib/events.ts`
      `useImportEvents` mutation invalidating occurrences/aggregates/tags. RTL test.
      _Req 5.5_

---

## Definition of done (per feature)

- Backend + frontend tests pass (`rtk uv run pytest`, Vitest).
- `uv run ruff format .` and `rtk uv run ruff check .` clean.
- New response fields optional/nullable; V1 paths still work.
- Every new query path scoped to the current user.
- Feature is wired into the running dashboard — no orphaned code.
