# Product

## What this is
A personal **capacity-forecasting and load-budgeting** tool that uses a calendar as its
interface. It is **not** a general-purpose calendar. The calendar is the UI; the product is
the forecast. The core job: let the user see how much time, energy, and money an upcoming
stretch (day / week / month / year) will demand *before* it arrives, so they can adjust and
avoid burning out.

The product name is **Capaveo** (pending trademark + app-store clearance; see
`.kiro/steering/naming.md`). Use this name in product-facing code and documentation.

## The resource model (time / energy / money)
Three numeric resources exist from day one:

- **Time** — auto-derived from event duration. Never hand-entered as a cost.
- **Energy** — user-estimated. **Signed**: restorative events (rest, a recharging dinner)
  carry negative energy. Energy may go negative.
- **Money** — user-estimated. Non-negative.

"A certain category of people" is one of the user's burnout triggers. It is **proxied by
the Energy measure** and facilitated through the **tag dimension**: tag events by people
category, then use per-tag aggregation to see the time/energy/money that category consumes.

## V1 scope
- View/edit events at day / week / month / year granularity.
- Color-code periods by resource intensity (relative-within-the-current-view scaling, with
  a legend). A badge/symbol indicates recurrence.
- Flat tags/categories (tags may carry an optional 'people' kind). No hierarchy.
- Per-period totals only. The user self-regulates; there are no hard budgets or alerts yet.
- Optional, user-initiated actual-cost logging with estimated-vs-actual variance.
- CSV export. Hand-enter only.
- Cloud-hosted, authenticated, single real user, but schema keyed by user_id so it is
  **multi-user-ready**. No sharing/teams.

## V2 (in progress)
V2 is officially open. In scope for V2: cumulative/rolling load across periods; hard
budgets and overload alerts; user-tuned absolute color thresholds; estimated-vs-actual
variance; CSV import; **calendar import/sync** — two-way, **Google first** (Microsoft and
Apple on the same abstraction later), **last-writer-wins** conflict resolution, **manual
(endpoint-triggered) sync** for now with background automation deferred. See
`.kiro/specs/v2-calendar-sync/`.

## Still deferred (V2+/later)
Background/scheduled calendar sync, workers, and webhooks; Microsoft/Apple sync providers;
per-field conflict merge; syncing resource costs to/from external calendars; holiday
calendars; per-occurrence recurrence field overrides; sharing/teams; xlsx;
estimation-calibration analytics.

## Non-negotiable
Auth with per-user data isolation is mandatory and never deferrable. This service holds
personal and financial data and must never be exposed unauthenticated.
