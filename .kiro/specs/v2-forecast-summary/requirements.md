# Forecast Summary ("Is the upcoming stretch survivable?") — Requirements

> Status: **Documented for future reference — not yet scheduled.** Captured while building the
> people-category energy view (`v2-people-load`). No design/tasks yet.

## Overview

`product.md` is emphatic: *"the calendar is the UI; the product is the forecast."* Today the app
leans calendar-first. Rolling load and budgets exist, but nothing answers the product's core
question in a single glance:

> **Is the upcoming stretch survivable?**

This feature is a **forward-looking summary** over the next N periods (weeks by default) that reads
capacity at a glance — projected time/energy/money load per upcoming period, how each compares to
the user's budgets (where set) and to their own recent baseline, and a plain-language verdict per
period (e.g. "heavy," "manageable"). It is a *read* over data that already exists (events, costs,
budgets, rolling totals); it introduces no new cost model.

Single-user, but every query stays `user_id`-scoped — non-negotiable.

## Why this is distinct from what already exists

- **Rolling load** (`v2-load-forecasting` §2) computes trailing-window running totals over a chosen
  window. That is backward/trailing. This feature is **forward**: it projects the *next* N periods
  from recurring events + one-offs already on the calendar.
- **Budgets + breaches** (`v2-load-forecasting` §3) flag a period that exceeds a limit *within a
  queried range*. This feature front-loads that into a compact "next N periods" verdict view rather
  than requiring the user to scan the calendar.
- **Calibration** answers "how wrong are my estimates?"; this answers "given my estimates, what is
  coming?"

## Requirement 1 — Forward projection over upcoming periods

**User story:** As someone avoiding burnout, I want to see the projected load for each of the next N
periods before they arrive, so I can adjust while there is still time.

### Acceptance criteria
1.1. THE SYSTEM SHALL project per-period totals (time, energy signed, money) for the next N periods
     starting from "now," at a chosen granularity (day/week/month), by expanding recurring events
     and including one-offs — reusing the existing occurrence-expansion + aggregation path.
1.2. N and granularity SHALL be caller-controllable with sane defaults (e.g. 8 weeks).
1.3. THE projection SHALL be scoped to the current user only.
1.4. Energy SHALL remain signed (restorative events reduce projected load).

## Requirement 2 — Per-period verdict / capacity read

**User story:** I want each upcoming period labeled at a glance, not just numbered, so I can spot the
dangerous stretch instantly.

### Acceptance criteria
2.1. WHERE the user has a budget for a resource+granularity, THE SYSTEM SHALL compare each projected
     period against it and classify the period (e.g. within / near / over budget) per resource.
2.2. WHERE no budget exists for a resource, THE SYSTEM SHALL fall back to a relative-to-baseline
     signal (the projected value vs. the user's own recent trailing average) rather than showing
     nothing — with the fallback nature made explicit in the response.
2.3. THE classification thresholds SHALL be documented and consistent with the existing absolute vs.
     relative intensity modes (`v2-load-forecasting` §4) so the two views agree.
2.4. THE SYSTEM SHALL NOT invent hard alerts or block anything; this is advisory (consistent with
     "the user self-regulates" in `product.md`).

## Requirement 3 — Forecast summary API

### Acceptance criteria
3.1. THE SYSTEM SHALL expose an authenticated endpoint returning the projected periods with totals,
     per-resource classification, and the baseline used for any fallback.
3.2. THE response SHALL be additive/backward-compatible and reuse existing schemas
     (`ResourceTotals`, budget/breach markers) where possible rather than duplicating them.
3.3. THE endpoint SHALL require authentication and never expose another user's data.

## Requirement 4 — Forecast summary UI

### Acceptance criteria
4.1. THE frontend SHALL show a compact "next N periods" summary (a strip/heatmap of upcoming
     periods) with the per-period verdict and the ability to drill into a period.
4.2. THE summary SHALL make the survivability read obvious (color + label + the driving resource),
     using the existing legend/intensity conventions.
4.3. WHERE there is insufficient forward data (empty calendar), THE panel SHALL show a clear empty
     state, not a broken chart.
4.4. THE panel SHALL fetch via TanStack Query and render with Recharts/existing components,
     consistent with the dashboard.

## Open questions (resolve at design time)

- Baseline definition for the no-budget fallback: trailing N periods average, median, or a
  user-tuned anchor? Should agree with the absolute-threshold anchor from `v2-load-forecasting` §4.
- Does "now" snap to the start of the current period or the exact instant? (Affects the first,
  partial period.)
- Multi-resource verdict: one combined label, or per-resource labels? Leaning per-resource to avoid
  hiding which resource is the problem.

## Out of scope

Predictive modeling beyond expanding scheduled events (no ML/trend extrapolation of *unscheduled*
load), notifications/reminders, and any change to the underlying cost model. This is a forward read
of already-scheduled load, presented for self-regulation.
