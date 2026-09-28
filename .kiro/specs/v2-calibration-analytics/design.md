# Calibration Analytics — Design

## Constraints & reuse

- No schema change. Calibration reads `EventCost.estimated_amount` / `actual_amount` directly.
- **Event-level, not occurrence-level** (see requirements): iterate the user's events and their cost
  rows, not expanded occurrences, so a recurring event's single logged actual counts once.
- Thin router, logic in `services/calibration.py`, user-scoped reads via the existing
  `list_events` repository (which already eager-loads costs and tags).

## Backend

### Data source
`repositories.events.list_events(db, user_id)` already returns events with `selectinload(costs, tags)`.
Calibration filters those in-memory to cost rows with a non-null `actual_amount`, optionally within a
date range on `event.start_at`.

### Service — `services/calibration.py`
```
@dataclass
class CalibrationStat:
    resource_key: str
    sample_count: int
    total_estimated: Decimal
    total_actual: Decimal
    mean_signed_error: Decimal        # (actual - estimated) averaged over samples
    mean_pct_error: Decimal | None    # averaged (actual-estimated)/estimated, skipping est==0
```

Functions:
- `calibrate(events, start=None, end=None) -> CalibrationReport`
  - `by_resource: dict[str, CalibrationStat]` for energy, money (time excluded).
  - `by_tag: dict[str, dict[str, CalibrationStat]]` — tag name (or "(untagged)") -> per-resource stat.
  - A resource/tag with no logged-actual samples is omitted (not zero-filled) → satisfies AC 1.3.
- Percentage error: for each sample skip when `estimated == 0` (AC 1.4); if all samples in a group
  have zero estimate, `mean_pct_error` is None.
- Date filtering by `event.start_at` within `[start, end]` when provided.

Sign convention: positive signed error = actual exceeded estimate = **under-estimated**; negative =
over-estimated. The UI labels this explicitly rather than relying on the reader to know the sign.

### Schema — `schemas/calibration.py`
`CalibrationStatOut` (mirrors the dataclass), `TagCalibrationOut { tag, stats: list[CalibrationStatOut] }`,
`CalibrationReportOut { by_resource: list[CalibrationStatOut], by_tag: list[TagCalibrationOut] }`.

### Router — `routers/calibration.py` (prefix `/calibration`)
`GET /calibration?start=&end=` → `CalibrationReportOut`, `get_current_user`-scoped, 400 if end < start.
Register in `main.py`.

## Frontend

- `lib/calibration.ts` — `useCalibration(startISO?, endISO?)` TanStack Query hook + `Calibration`
  types mirroring the schema.
- `components/CalibrationPanel.tsx` — a card with:
  - Per-resource summary rows: sample count, mean signed error, mean % error, an over/under label.
  - A per-tag Recharts bar chart of mean signed error (diverging: under-estimate vs over-estimate),
    sorted by magnitude, plus a fallback table.
  - Empty state when `by_resource` is empty (AC 4.3).
- Wire into `dashboard/page.tsx` (dynamic import, `ssr: false`, consistent with the other panels).

## Testing

- Backend `tests/test_calibration.py`: signed + pct error math; absent-actual excluded; zero-estimate
  skipped in pct; per-tag grouping incl. multi-tag and untagged; date-range filtering; user isolation;
  the recurring-event-counted-once guarantee (an event with an rrule contributes one sample).
- Frontend `__tests__/calibrationpanel.test.tsx`: renders per-resource bias with over/under labels,
  renders/handles the empty state.

## Notes / deferred
No estimate auto-correction, no confidence intervals, no bias-over-time trend (all out of scope).
