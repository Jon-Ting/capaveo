# Capaveo UI/UX Remediation — Tasks

Actionable remediation plan derived from a UI/UX review of `frontend/`. Each task is
self-contained (problem, files, change, acceptance, tests) so it can be picked up without
other context. Work top-down: **P0 → P1 → P2 → P3**. IDs in parentheses (e.g. `C1`) trace
back to the original review.

Scope is the frontend only: Next.js 15 (App Router, `output: 'export'`), React 19, TanStack
Query 5, FullCalendar 6, Recharts 2. Do not change the FastAPI backend unless a task says so.

## How to work

- Test-driven, each task a working increment. Existing tests live in `frontend/__tests__/`
  (Vitest + React Testing Library). Add/extend tests alongside each behavioral change.
- Verify from `frontend/`:
  - `npm run test` (vitest run)
  - `npm run lint` (next lint)
  - `npx tsc --noEmit` (types must be clean)
  - `npm run build` (static export must succeed)
- Match existing patterns: data hooks in `lib/*.ts`, panels dynamically imported with
  `ssr: false` in `app/dashboard/page.tsx`, styles as CSS classes + CSS vars in
  `app/globals.css` (avoid new inline-style sprawl).
- Items marked **[verify in browser]** depend on runtime behavior; confirm against a running
  instance (`docker compose up`) and lock in with a test where practical.
- Prefer small, focused PRs grouped by section. Update this file's checkboxes as you go.

---

## P0 — Core job / integrity (do first)

- [x] **1. (C1) Fix calendar intensity coloring so it reacts to controls and data**
  - Files: `components/CalendarView.tsx` (+ new test `__tests__/calendarview.test.tsx`).
  - Problem: day-cell colors and the over-budget border are painted imperatively inside
    FullCalendar's `dayCellDidMount` (`el.style.backgroundColor`, `el.style.boxShadow`).
    `dayCellDidMount` runs once per cell mount, so changing **Color by** or **Money bias**
    recomputes `dayColors`/`breachedDays` but does not repaint already-mounted cells until a
    view switch / navigation forces a remount. Separately, `useAggregates` (`buckets`) has no
    loading gate and resolves independently of `useOccurrences`, so colors can be missing on
    first paint. This is the product's core feature.
  - Change: drive the coloring declaratively so it re-renders with React state. Preferred:
    render a `dayCellContent` (or `dayCellDidMount` replacement) overlay whose background and
    breach outline are computed from `dayColors`/`breachedDays` on every render, so switching
    resource or receiving `buckets` updates the view without navigation. If a render-prop
    overlay is impractical, fall back to forcing a remount via a `key` on `<FullCalendar>` that
    includes `activeResource` — but preserve the current visible date/view (do not jump the
    calendar back to today). Also expose the breach reason as text, not only a hover `title`
    (see task 12).
  - Acceptance: toggling **Color by** and **Money bias** recolors the currently visible month
    immediately with no navigation; colors appear on first load once aggregates arrive; the
    over-budget indicator updates the same way. **[verify in browser]**
  - Tests: add a test that renders the calendar, changes the resource, and asserts day styling
    reflects the new resource (mock `useOccurrences`/`useAggregates`). Existing
    `__tests__/calendar-intensity.test.ts` only covers the pure `intensity` helpers — keep it.

- [x] **2. (E1) Surface real error states instead of empty states**
  - Files: `LoadView.tsx`, `TagBreakdown.tsx`, `PeopleLoadPanel.tsx`, `CalibrationPanel.tsx`,
    `ForecastSummaryPanel.tsx`, `CalendarView.tsx`, `BudgetManager.tsx`, `TagManager.tsx`,
    `ConnectionsManager.tsx`; `lib/providers.tsx`; new shared component (e.g.
    `components/QueryState.tsx`).
  - Problem: every read panel destructures only `{ data, isLoading }` and falls back to
    `data ?? []`, so a failed request renders a normal empty state (e.g. "No events in this
    window yet."). There is no `isError` path and no `ErrorBoundary`. Backend/network failures
    are invisible.
  - Change: read `isError`/`error`/`refetch` from each query and render a distinct, retryable
    error state (message + "Try again" button calling `refetch`). Factor a small shared
    component to avoid repetition. Add an `ErrorBoundary` around the dashboard content in
    `lib/providers.tsx` (or `app/dashboard/page.tsx`) as a catch-all.
  - Acceptance: when a query fails, the panel shows an error with a working retry, clearly
    different from the empty state; a thrown render error is caught by the boundary rather than
    blanking the app.
  - Tests: for at least `LoadView` and one table panel, mock the query into an error state and
    assert the error UI (not the empty copy) renders and retry calls `refetch`.

- [x] **3. (S1) Clear cached user data on logout**
  - Files: `lib/auth.tsx`.
  - Problem: `useLogout.onSuccess` only sets the `session` query to `null`; all other cached
    queries (events, costs, budgets, tags, people-load, connections) remain in the React Query
    cache. On a shared device or via back-navigation the previous user's personal/financial
    data can be exposed. Per-user isolation is a non-negotiable product rule.
  - Change: call `qc.clear()` (or remove all non-session queries) in `useLogout.onSuccess` so
    the cache is emptied on logout. Confirm the login screen then refetches a fresh session.
  - Acceptance: after logout, no previously fetched user data remains in the query cache.
  - Tests: unit-test the logout mutation's `onSuccess` clears the cache (assert
    `queryClient.getQueryCache().getAll()` is empty, or that specific keys are gone).

---

## P1 — Significant UX harm

- [x] **4. (A1) Make the calendar the primary surface; add a global "New event" action**
  - Files: `app/dashboard/page.tsx`, `components/NavBar.tsx`, `components/CalendarView.tsx`
    (may need to lift the `EventModal` trigger).
  - Problem: the calendar (stated primary UI, and the only place to add an event) is the 6th of
    10 stacked panels, below four analytics panels. Adding an event requires scrolling past
    them.
  - Change: move the calendar to the top of the dashboard (or a dedicated section/tab), and add
    a persistent **New event** affordance in the `NavBar` that opens the `EventModal`. Keep the
    modal reusable from both entry points.
  - Acceptance: a user can add an event without scrolling; the calendar is visually primary.

- [x] **5. (A2) Introduce a shared date range; let the load chart move in time**
  - Files: new `lib/dateRange.tsx` (React context) or a small store; `LoadView.tsx`,
    `TagBreakdown.tsx`, `PeopleLoadPanel.tsx`, `CalendarView.tsx`, `app/dashboard/page.tsx`.
  - Problem: each panel owns its window and they disagree (`LoadView`/`TagBreakdown`
    month−1…+3, `CalendarView` month−2…+4, `PeopleLoadPanel` today…+30/90/365). Worse,
    `LoadView`'s window is `useState(defaultWindow)` with **no setter**, so its chart can never
    be scrolled/zoomed to another range.
  - Change: add a single shared date range (context/provider) that panels read from, with
    prev/next/range controls; at minimum give `LoadView` working range navigation. Keep panels
    consistent about what period they show.
  - Acceptance: changing the shared range updates the panels together; `LoadView` can navigate
    to other ranges.
  - Tests: `LoadView` test asserting a range change refetches/re-renders with the new window.

- [x] **6. (A3) Reduce simultaneous fetching / refetch churn**
  - Files: `lib/providers.tsx`, `app/dashboard/page.tsx`.
  - Problem: all 10 panels mount unconditionally and each fires a query on load; with default
    `staleTime: 0` and `refetchOnWindowFocus: true`, every tab refocus refetches everything —
    producing stacked spinners, layout shift, and redundant traffic.
  - Change: set sensible `QueryClient` defaults (e.g. a non-zero `staleTime`, and
    `refetchOnWindowFocus: false` for heavy panels), and/or group panels into tabs or lazy-mount
    on scroll so they don't all fetch at once.
  - Acceptance: a normal dashboard visit issues fewer concurrent requests; refocusing the tab
    does not refetch every panel.

- [x] **7. (AX1) Give the event modal proper focus management**
  - Files: `components/EventModal.tsx` (+ `__tests__/eventmodal.test.tsx`).
  - Problem: `role="dialog"` + `aria-modal` are set, but there is no focus trap, no autofocus
    into the dialog, no Escape-to-close, no focus restoration to the trigger on close, and the
    backdrop is not click-to-dismiss.
  - Change: focus the first field on open; trap Tab within the dialog; close on Escape; restore
    focus to the triggering element on close; make backdrop click dismiss (guard against
    accidental close while busy). Label the dialog via `aria-labelledby` pointing at its heading.
  - Acceptance: keyboard users cannot tab out of the modal; Escape closes it; focus returns to
    the trigger; a screen reader announces the dialog name.
  - Tests: assert autofocus, Escape closes, and focus is trapped (Tab from last element wraps).

- [x] **8. (F1) Confirm destructive actions**
  - Files: `EventModal.tsx` (delete event — whole recurring series), `TagManager.tsx` (delete
    tag), `BudgetManager.tsx` (delete budget), `ConnectionsManager.tsx` (disconnect).
  - Problem: each deletes on a single click with no confirmation and no undo. Deleting a tag
    likely untags events and orphans tag-scoped budgets; deleting a recurring event drops the
    whole series; disconnect stops sync.
  - Change: add a confirmation step (dialog or an undo toast) before destructive mutations. For
    tag delete, warn when the tag is in use by events or referenced by budgets.
  - Acceptance: destructive actions require explicit confirmation; the tag-delete warning
    appears when applicable.
  - Tests: assert the mutation does not fire until confirmed.

- [x] **9. (E2) Handle CSV export success and failure**
  - Files: `components/NavBar.tsx` (`onExport`), possibly `lib/api.ts` (`downloadFile`).
  - Problem: `downloadFile` throws on a non-OK response, but `onExport` has no `catch`; the
    `finally` resets the button so a failed export looks like nothing happened (and produces an
    unhandled rejection). There is also no success feedback.
  - Change: wrap the export in try/catch, show an error message on failure and a brief success
    confirmation on completion.
  - Acceptance: export failure shows an error; success is confirmed; no unhandled rejection.
  - Tests: `navbar.test.tsx` — mock `downloadFile` to reject and assert an error is shown.

- [x] **10. (AX2) Provide accessible alternatives for charts**
  - Files: `LoadView.tsx`, `PeopleLoadPanel.tsx`, `CalibrationPanel.tsx`.
  - Problem: Recharts SVGs have no roles, summaries, or data-table fallback, so non-visual users
    get nothing from the primary visualizations.
  - Change: add a visually-hidden data table (or an `aria`/`role="img"` summary) alongside each
    chart conveying the same values. `PeopleLoadPanel`/`CalibrationPanel` already have adjacent
    tables — ensure they are associated with the chart; add one for `LoadView`.
  - Acceptance: each chart has an equivalent text/table representation reachable by assistive
    tech.

- [x] **11. (AX5) Announce error and status messages**
  - Files: `AuthForm.tsx`, `EventModal.tsx`, `TagManager.tsx`, `BudgetManager.tsx`,
    `ConnectionsManager.tsx`, `EventImport.tsx`.
  - Problem: `<p className="error">` has no `role="alert"`/`aria-live`, so validation and API
    errors are silent to assistive tech. (`ForecastSummaryPanel` already uses
    `aria-live="polite"` — copy that pattern.)
  - Change: add `role="alert"` (assertive) to error paragraphs and `aria-live="polite"` to
    non-critical status messages (e.g. import summary).
  - Acceptance: errors are announced when they appear.

- [x] **12. (AX3) Stop relying on color alone**
  - Files: `CalendarView.tsx` (day intensity + breach), `LoadView.tsx` / `PeopleLoadPanel.tsx` /
    `CalibrationPanel.tsx` (chart bars).
  - Problem: calendar intensity (background only), budget breach (red border + mouse-only
    `title`), and chart series encode meaning by color alone (WCAG 1.4.1). The breach `title`
    tooltip is invisible on touch/keyboard.
  - Change: add non-color cues — a per-day `aria-label` with the load value and breach state, a
    visible icon/marker for breached days, and text labels/patterns for chart series.
  - Acceptance: breach and intensity are perceivable without color and on touch/keyboard.

- [x] **13. (AX4) Add a page `h1` and a `main` landmark; make the brand a link**
  - Files: `app/dashboard/page.tsx`, `components/NavBar.tsx`.
  - Problem: the dashboard has no `h1` (panels start at `h2`), no `<main>` landmark, and the
    brand is a non-interactive `<span className="nav-title">`.
  - Change: add an `h1` (visually hidden if the design needs it), wrap dashboard content in
    `<main>`, and make the brand a link to `/dashboard`.
  - Acceptance: one `h1` per page; a `main` landmark exists; the brand navigates home.

- [x] **14. (C2) Complete recurrence editing scope**
  - Files: `components/EventModal.tsx`; verify against backend recurrence/EXDATE support before
    building UI.
  - Problem: recurrence presets are `FREQ=…` only (no UNTIL/COUNT/INTERVAL). Editing a recurring
    event edits the whole series and delete removes the whole series — there is no
    "this occurrence" path, so the product's EXDATE (single-occurrence cancel) is unreachable
    from the UI.
  - Change: expose a recurrence end (until/count), and add a "delete this occurrence" action
    that writes an EXDATE. Confirm the backend contract first; if single-occurrence delete is
    out of scope, note it explicitly rather than leaving a dead capability.
  - Acceptance: users can set a recurrence end and cancel a single occurrence (or the limitation
    is documented in the UI).

- [x] **15. (V1) Centralize and correct number/money formatting**
  - Files: new `lib/format.ts`; `LoadView.tsx`, `ForecastSummaryPanel.tsx`, `PeopleLoadPanel.tsx`,
    `TagBreakdown.tsx`, `CalibrationPanel.tsx`, `EventModal.tsx` (variance display).
  - Problem: money uses `toFixed(1)` in `LoadView` totals but `toFixed(2)` elsewhere; energy
    decimals vary; there is no currency symbol, thousands separator, or locale formatting.
  - Change: add shared formatters (money, energy, hours) using `Intl.NumberFormat`; use them
    everywhere a resource value is rendered.
  - Acceptance: money and energy render consistently across all panels.
  - Tests: unit-test the formatters.

---

## P2 — Consistency & polish

- [x] **16. (R1) Add responsive styles**
  - Files: `app/globals.css`, `components/EventModal.tsx` (modal rows).
  - Problem: no media queries at all. `.load-controls`, `.row`, `.totals-row`, and the NavBar
    right group are `display:flex` with no `flex-wrap` (overflow on narrow screens); tables
    (`.breakdown`) have no scroll container; the FullCalendar toolbar (7 buttons) is cramped on
    mobile.
  - Change: add breakpoints; allow controls/rows to wrap; stack modal start/end datetime inputs
    on small screens; wrap tables in an `overflow-x` container; simplify the calendar toolbar on
    narrow viewports.
  - Acceptance: usable at ~360px wide with no horizontal overflow. **[verify in browser]**

- [x] **17. (V2) Consistent loading UI**
  - Files: all panels; new `components/Loading.tsx` (or a skeleton).
  - Problem: five different loading strings (`Loading…`, `Loading load…`, `Loading forecast…`,
    `Loading calendar…`, `Loading events…`) as bare `<p>`; no skeletons.
  - Change: one shared loading component with consistent wording (skeletons preferred for
    panels).
  - Acceptance: loading states look and read consistently.

- [x] **18. (V3) Consistent busy-button states**
  - Files: `AuthForm.tsx`, `EventModal.tsx` (currently show `…`), and other action buttons.
  - Problem: `AuthForm`/`EventModal` show a cryptic `…` while pending; others show
    `Exporting…/Syncing…/Importing…`. No `aria-busy`.
  - Change: use a consistent "<verb>…" label and add `aria-busy` to pending buttons.
  - Acceptance: pending buttons read consistently and expose `aria-busy`.

- [x] **19. (D1) Remove or clarify the "Money bias" control**
  - Files: `components/CalendarView.tsx`.
  - Problem: **Color by** already offers money; the separate **Money bias** checkbox just forces
    money and disables the select — two controls for one outcome, with an unclear label.
  - Change: remove the checkbox (money is selectable) or repurpose/rename it to a distinct,
    labeled behavior. Simplify the related `priorResource` state.
  - Acceptance: one clear control governs calendar coloring.

- [x] **20. (AX6) Add `aria-pressed` to modal tag toggles**
  - Files: `components/EventModal.tsx`.
  - Problem: tag chips are toggle `<button>`s indicated by class only, with no `aria-pressed`.
    (`ForecastSummaryPanel` tiles do this correctly.)
  - Change: add `aria-pressed={selected}` to each tag chip button.
  - Acceptance: toggle state is exposed to assistive tech.

- [x] **21. (F2) Improve the auth form**
  - Files: `components/AuthForm.tsx`, `app/register/page.tsx`.
  - Problem: inputs lack `autoComplete` (`username` / `current-password` / `new-password`), no
    `autoFocus`, and register reuses the login form (no confirm-password, no password rules).
  - Change: add appropriate `autoComplete` values (login vs register), autofocus the email
    field, and on register show password requirements (and optionally confirm-password).
  - Acceptance: password managers recognize the fields; register communicates password rules.

- [x] **22. (F3) Clarify tag creation from the event modal**
  - Files: `components/EventModal.tsx`.
  - Problem: "Add tag" persists a new global tag immediately; if the event is cancelled the tag
    remains. Tag creation there also lacks the color/people-kind options available in
    `TagManager`.
  - Change: either defer tag creation until the event is saved, or make it explicit that the tag
    is created immediately; align capabilities with `TagManager` where reasonable.
  - Acceptance: tag-creation behavior is predictable and communicated.

- [x] **23. (D4) Differentiate or merge TagBreakdown and PeopleLoadPanel**
  - Files: `components/TagBreakdown.tsx`, `components/PeopleLoadPanel.tsx`,
    `app/dashboard/page.tsx`.
  - Problem: the two panels present largely overlapping tag-load data adjacently, inviting
    "which table is right?" confusion.
  - Change: merge them, or clearly frame `PeopleLoadPanel` as a filtered (people-kind) view of
    the breakdown, with distinct headings/placement.
  - Acceptance: the relationship between the two views is unambiguous.

- [x] **24. (D2) Fix the legend "neutral/zero" swatch mismatch**
  - Files: `components/CalendarView.tsx`, `components/LoadView.tsx`, `lib/intensity.ts`.
  - Problem: zero/empty renders `transparent` in the grid/chart, but the legend paints that
    swatch `#eee`.
  - Change: make the legend swatch match what the grid actually shows for zero.
  - Acceptance: legend and rendering agree.

- [x] **25. (D3) Normalize select-option casing**
  - Files: `LoadView.tsx`, `BudgetManager.tsx`, `ForecastSummaryPanel.tsx`, `CalendarView.tsx`.
  - Problem: resource options are Capitalized ("Time/Energy/Money") while granularity/rolling/
    scale options are lowercase ("day", "relative", "off").
  - Change: pick one convention (recommend Capitalized labels) and apply consistently.
  - Acceptance: option casing is consistent across selects.

- [x] **26. (N4) Explain jargon in the UI**
  - Files: `LoadView.tsx` (rolling units), `ForecastSummaryPanel.tsx` ("Anchor", "Signal",
    "basis"), `CalendarView.tsx` ("Money bias" if kept).
  - Problem: terms like "Anchor", "Signal", "basis", and "rolling (3/7)" (units unlabeled —
    trailing buckets) appear without explanation.
  - Change: add short helper text or tooltips; label rolling units (e.g. "last 3 weeks").
  - Acceptance: a first-time user can interpret each control/label.

---

## P3 — Minor

- [x] **27. (N1) Polish first-load / brand states** — `app/page.tsx`, `components/AuthGuard.tsx`
  show a bare "Loading…" with no branding/spinner; add a minimal branded loading state.
- [x] **28. (N2) Fix "heaviest period" semantics** — `LoadView.tsx` uses `Math.abs`, so a
  strongly restorative (negative-energy) period can be reported as "heaviest" with a negative
  number; clarify label or handle sign.
- [x] **29. (N3) Improve chart axis/tooltip labels** — `LoadView.tsx` (and others) render raw
  `period` keys (ISO week/day strings) with default tooltips; format axis ticks and tooltips.
- [x] **30. (Bonus) Verify timezone handling of day attribution** — events use local
  `datetime-local` → ISO UTC (`lib/datetime.ts`) while aggregation keys by UTC day
  (`lib/intensity.ts` `dateKey`). For users far from UTC, late-night events may land on the
  wrong calendar day. Confirm expected behavior with the backend and document/fix if needed.
  **[verify in browser]**

---

## Definition of done (per section)

Vitest + RTL tests pass (`npm run test`); `npm run lint` clean; `npx tsc --noEmit` clean;
`npm run build` (static export) succeeds; new behavior verified in a running instance for
**[verify in browser]** items; checkboxes in this file updated. Every data query stays
`user_id`-scoped (enforced by the backend, but do not add client code that bypasses it).
