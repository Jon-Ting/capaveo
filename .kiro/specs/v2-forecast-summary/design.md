# Forecast Summary — Design

## Decision summary

The feature is a compact **forward read** over existing events, recurrence expansion, resource
costs, and budgets. It adds no new persistence or cost model.

- **Endpoint:** `GET /aggregates/forecast?granularity=week&periods=8`
- **Default:** eight upcoming full UTC weeks; allowed granularities are day, week, and month; the
  caller-controlled count is bounded to 1–52 before recurrence expansion.
- **Period start:** the next full UTC period boundary. A future load forecast should not call an
  already-in-progress day/week/month a complete upcoming period. If the request is exactly on a
  boundary, that period is included.
- **Projection:** expand current-user events over a combined historical + future range, then use a
  half-open `[start, end)` filter so an event exactly at the terminal boundary never creates an
  N+1 period. Recurrence/EXDATE semantics stay in `expand_event_occurrences()`.
- **Baseline:** the preceding equal number of **fixed, densified** full periods, averaged per
  resource. Empty periods count as zero; there is no baseline when the entire historical window has
  no scheduled load. This deliberately does not reuse `apply_rolling()`, which operates only over
  nonempty buckets.

## Backend shape

`app/services/forecast_summary.py` owns period math, densification, baseline calculation, and
assessment policy. The aggregate router stays thin: authenticate, validate/bound query inputs, call
the service, return the schema.

The response uses existing `ResourceTotals` and `BreachMarker` types:

```text
ForecastSummary
├── granularity, start, end
├── baseline: ResourceTotals | null
└── periods[]
    ├── period, totals
    ├── breaches[]                 # existing exact over-budget details
    └── assessments[]
        ├── resource_key, tag?
        ├── status                 # within | near | over | manageable | heavy | restorative | unavailable
        ├── basis                  # budget | baseline | unavailable
        ├── amount
        └── anchor                 # budget limit or historical mean, where applicable
```

### Assessment policy (V1 of this feature)

1. A global budget for a resource and matching granularity is the main period-wide anchor:
   - `within`: below 80% of its limit
   - `near`: 80–100% inclusive
   - `over`: above 100%
   - zero-valued limits are safe: zero is `within`, any positive load is `over`.
2. Tag-scoped budgets get an additional assessment only in a period where that tag occurs. Existing
   `BreachMarker`s continue to expose exact tag/global overages.
3. If a resource has no **global** budget, its period-wide assessment uses the historical mean:
   - `heavy`: at least 120% of a positive baseline, or any positive load against a zero baseline
   - `manageable`: otherwise
   - `unavailable`: the history window had no scheduled load
4. Energy remains signed. Any negative energy value is `restorative`, never a budget breach. This
   takes precedence over a baseline/budget status so a restorative category is not shown as danger.

The service requests tag breakdowns only when tag-scoped budgets exist. It keeps those internal
unless a future response needs them; the compact API returns totals, assessments, and breaches.
Every data read is scoped to `get_current_user`; clients never supply a user ID, time range, or
baseline.

## Frontend

`useForecastSummary(granularity, periods)` is a TanStack Query hook with its own `forecast` key.
`ForecastSummaryPanel` renders near the top of the dashboard before the broad load chart:

- default control state: next 8 weeks;
- lightweight controls for granularity and N periods;
- a compact period strip, colored from its highest-severity assessment and labeled with the driving
  resource/status;
- selecting a tile reveals the three totals, the applicable baseline/budget anchor, and detailed
  assessments below the strip; and
- a clear empty state when every projected period is zero.

Event, tag, budget, CSV-import, and sync mutations invalidate the `forecast` query alongside their
existing aggregate/occurrence invalidations.

## Tests

Backend tests fix the service clock and cover exact period boundaries, densification, one-offs,
RRULE + EXDATE, signed restorative energy, budget status (global/tag), baseline fallback,
validation, unauthenticated access, and isolation. Frontend RTL tests cover empty state, a driving
verdict, controls, and selected-period detail.

## Out of scope

Notifications, automatic schedule changes, predictive modeling of unscheduled work, custom policy
thresholds, and calendar navigation coupling. A selected tile's in-panel detail is the intentional
V1 drill-down.
