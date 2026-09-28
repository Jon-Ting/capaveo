# Capaveo V2 — Requirements

## Overview

V2 moves Capaveo from "see this period's isolated load" to "see load building across periods,
know when it exceeds what you can handle, and trust the numbers." Five features make the recommended
cut, plus a prod-hardening carry-over from V1:

1. Rolling / cumulative load across periods
2. Hard budgets + overload alerts
3. User-tuned absolute color thresholds
4. Estimated-vs-actual variance surfacing
5. CSV import
6. Production hardening (env-driven cookie/secret) — non-negotiable before hosting

All features are single-user but schema stays `user_id`-keyed. Per-user data isolation is
mandatory on every new query path — never deferrable.

---

## Requirement 1 — Rolling / cumulative load

**User story:** As someone forecasting my capacity, I want to see load accumulate over a sliding
window (not just per isolated period), so I can tell whether the stretch I'm heading into is heavy
even when no single day looks bad.

### Acceptance criteria
1.1. WHEN the user requests aggregates with a rolling window (e.g. trailing 7 or 30 days), THE SYSTEM
     SHALL return, for each period bucket, a rolling total for each resource summed over the window
     ending at that bucket.
1.2. THE SYSTEM SHALL compute rolling totals from the same occurrence expansion used by per-period
     aggregation, so recurring events and EXDATE cancellations are reflected identically.
1.3. THE SYSTEM SHALL support rolling windows at the day and week granularities at minimum.
1.4. WHERE energy is the resource, THE SYSTEM SHALL preserve sign in the rolling total (restorative
     events reduce cumulative energy load).
1.5. THE frontend SHALL render the rolling curve as a line/area series overlaid on the existing
     per-period bars in the load view.
1.6. THE rolling computation SHALL be scoped to the current user's events only.

---

## Requirement 2 — Hard budgets + overload alerts

**User story:** As someone avoiding burnout, I want to set per-resource ceilings for a period and be
warned when an upcoming period exceeds them, so I can adjust before the period arrives.

### Acceptance criteria
2.1. THE SYSTEM SHALL let the user create, read, update, and delete budgets, each with a resource,
     a granularity (day/week/month/year), a limit amount, and an optional tag scope.
2.2. WHERE a budget has a tag scope, THE SYSTEM SHALL compare only that tag's aggregated load
     against the limit.
2.3. WHEN aggregated load for a period exceeds a matching budget's limit, THE SYSTEM SHALL mark that
     period as breached for that resource, returning the limit, the actual, and the overage.
2.4. THE SYSTEM SHALL only ever read, apply, or return budgets owned by the current user.
2.5. THE SYSTEM SHALL validate budget input: limit amount non-negative, granularity from the allowed
     set, resource must exist, tag (if given) must belong to the user.
2.6. THE frontend SHALL show budget thresholds on the load view and a breach indicator on breached
     periods in both the load view and the calendar.
2.7. THE frontend SHALL provide a budget-management screen for CRUD, mirroring the tag manager.
2.8. WHEN a budget references a tag that is later deleted, THE SYSTEM SHALL remove or neutralize that
     budget rather than orphan it (cascade on tag delete).

---

## Requirement 3 — User-tuned absolute color thresholds

**User story:** As someone comparing load across time, I want colors to mean the same load level in
any period, so a heavy week looks heavy whether or not it's the heaviest week on screen.

### Acceptance criteria
3.1. THE SYSTEM SHALL support an absolute color-scaling mode in addition to the existing
     relative-within-view mode.
3.2. WHERE absolute mode is active AND a budget exists for the resource, THE SYSTEM SHALL key the
     color scale off the budget limit (at-limit = full intensity).
3.3. WHERE absolute mode is active AND no budget exists, THE SYSTEM SHALL fall back to a per-user
     threshold value or to relative mode, without error.
3.4. THE user SHALL be able to switch between relative and absolute modes in the UI, and the legend
     SHALL reflect the active mode.
3.5. THE existing relative-within-view behavior SHALL remain the default and SHALL be unchanged when
     absolute mode is off.

---

## Requirement 4 — Estimated-vs-actual variance

**User story:** As someone whose forecast depends on estimates, I want to see where my estimates
diverge from what actually happened, so I know which categories I systematically misjudge.

### Acceptance criteria
4.1. THE SYSTEM SHALL aggregate actual amounts alongside estimated amounts per period and per tag,
     using the `actual_amount` already stored on event costs.
4.2. WHERE an occurrence has no logged actual for a resource, THE SYSTEM SHALL treat its actual
     contribution as absent (not zero) so variance is not falsely reported.
4.3. THE SYSTEM SHALL return, per period and per resource, the estimated total, the actual total
     (over occurrences that have actuals), and the variance.
4.4. THE frontend SHALL display estimated-vs-actual as an overlay in the load view and a variance
     column in the tag breakdown.
4.5. Time SHALL continue to be treated as derived-from-duration with no separate actual.

---

## Requirement 5 — CSV import

**User story:** As someone tired of hand-entering events, I want to upload a CSV in the same format
I can export, so I can bulk-load events.

### Acceptance criteria
5.1. THE SYSTEM SHALL accept a CSV upload whose columns match the existing export format
     (title, description, start_at, end_at, all_day, tz, rrule, duration_hours, energy/money
     estimated+actual, tags).
5.2. THE SYSTEM SHALL treat uploaded content as untrusted: validate every field, reject malformed
     rows with a clear per-row error, and cap file size and row count.
5.3. WHEN a row references tags, THE SYSTEM SHALL match existing user tags by name and create missing
     ones, all scoped to the current user.
5.4. THE SYSTEM SHALL validate each row the same way event creation does (end ≥ start, valid rrule,
     money non-negative) and SHALL NOT partially import a row that fails validation.
5.5. THE SYSTEM SHALL report an import summary: rows imported, rows skipped, and the reason per
     skipped row.
5.6. THE `duration_hours` column SHALL be treated as informational; start/end define the event.
5.7. THE import SHALL only ever create events owned by the current user.

---

## Requirement 6 — Production hardening (carry-over)

**User story:** As the operator of a service holding personal and financial data, I want auth
secrets and cookie flags driven by environment, so nothing insecure ships to a real host.

### Acceptance criteria
6.1. THE auth cookie `secure` flag SHALL be driven by an environment setting, defaulting to secure in
     non-dev environments.
6.2. THE SYSTEM SHALL refuse to start (or emit a hard warning) IF the JWT secret is left at its
     dev-only default in a non-dev environment.
6.3. THE `SameSite` and cookie configuration SHALL remain compatible with the statically-exported
     SPA calling the API with credentials.
6.4. No secret value SHALL be logged or returned in any response; secrets are referenced by env key
     name only.

---

## Out of scope for V2

Calendar import/sync (Google/Apple/Outlook), estimation-calibration analytics, holiday calendars,
per-occurrence recurrence field overrides, sharing/teams, xlsx export. These remain deferred and are
not addressed by this spec.
