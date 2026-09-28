# Calibration Analytics — Requirements

## Overview

V2 surfaced per-period estimated-vs-actual variance. Calibration analytics turns that into an
insight: **how biased are the user's estimates, and where?** It answers questions like "I
underestimate energy on people-category events by ~30%" so the user can correct their forecasting
habit, not just observe a single period's miss.

This is a V2.1 feature that builds on the actuals already stored on event costs. Single-user, but
every query stays `user_id`-scoped — non-negotiable.

## Key modeling constraint (why calibration is event-level, not occurrence-level)

A recurring event stores **one** estimated/actual pair on its cost row. Occurrence expansion copies
that pair onto every occurrence. Aggregating actuals across occurrences (as the per-period variance
view does) is fine for "load this month," but it is **wrong for calibration**: it would multiply a
single logged actual across N occurrences and distort the bias.

Therefore calibration operates on **event cost rows** (one estimate/actual per event), not expanded
occurrences. Only events whose cost has a logged `actual_amount` contribute.

## Requirement 1 — Per-resource estimation bias

**User story:** As someone whose forecast depends on estimates, I want to see whether I systematically
over- or under-estimate each resource, so I can adjust.

### Acceptance criteria
1.1. THE SYSTEM SHALL compute, per user-entered resource (energy, money), a calibration summary over
     events whose cost for that resource has a logged actual: sample count, total estimated, total
     actual, mean signed error (actual − estimated), and mean percentage error.
1.2. THE SYSTEM SHALL only include event cost rows where `actual_amount` is not null (absent, not
     zero) — an unlogged actual is not a data point.
1.3. WHERE no event has a logged actual for a resource, THE SYSTEM SHALL return an empty/None summary
     for that resource rather than fabricating zeros.
1.4. THE SYSTEM SHALL compute percentage error safely, skipping or flagging rows whose estimate is
     zero (no division by zero).
1.5. Time SHALL be excluded (it is derived from duration and has no estimate/actual pair).
1.6. THE computation SHALL be scoped to the current user's events only.
1.7. THE SYSTEM SHALL accept an optional date range (by event start) to scope the analysis.

## Requirement 2 — Per-tag estimation bias

**User story:** As someone tracking burnout triggers, I want bias broken down by tag, so I can see
which categories (e.g. a people-category) I misjudge most.

### Acceptance criteria
2.1. THE SYSTEM SHALL compute the same calibration summary per tag, per resource, over events
     carrying that tag with a logged actual.
2.2. An event with multiple tags SHALL contribute to each of its tags (consistent with existing
     per-tag aggregation).
2.3. Events with no tag SHALL be grouped under an "(untagged)" label.
2.4. THE per-tag breakdown SHALL be scoped to the current user and the optional date range.

## Requirement 3 — Calibration API

### Acceptance criteria
3.1. THE SYSTEM SHALL expose an authenticated endpoint returning the per-resource summary and the
     per-tag breakdown for the current user.
3.2. THE endpoint SHALL accept optional `start` and `end` query params (validated: end ≥ start).
3.3. THE endpoint SHALL require authentication and never expose another user's data.

## Requirement 4 — Calibration UI

### Acceptance criteria
4.1. THE frontend SHALL show a calibration panel with, per resource, the sample count and the bias
     (signed error and percentage), clearly labeled as over- or under-estimating.
4.2. THE panel SHALL show the per-tag breakdown (a chart and/or table), sorted so the largest bias is
     most visible.
4.3. WHERE there is insufficient data (no logged actuals), THE panel SHALL show a clear empty state
     explaining that actuals must be logged first, not a broken/zeroed chart.
4.4. THE panel SHALL fetch via TanStack Query and render charts with Recharts, consistent with the
     rest of the dashboard.

## Out of scope

Auto-adjusting estimates from calibration (suggesting corrected values), confidence intervals, and
time-trend-of-bias (bias-over-time series) — these are later refinements. This feature reports
current bias over a window; it does not change estimates or model trends.
