# Capaveo Review Remediation — Tasks

Plan for the problems found in the October 2026 user review and browser walkthrough. The
walkthrough ran Chromium set to Australia/Sydney against `docker compose up`, using the test
account `capaveo-review@example.com`. Each task states its own evidence, so it can be picked up
without the review documents. Work phase by phase, top-down within a phase. Every task should
end as a working, tested increment (see `.kiro/steering/tech.md`).

## How to work

- Backend (`backend/`): `uv run pytest` (needs the compose DB: `docker compose up -d db`), then
  `uv run ruff format .` and `uv run ruff check .`. Schema changes go through Alembic.
- Frontend (`frontend/`): `npm run test`, `npm run lint`, `npx tsc --noEmit`, `npm run build`.
- **Test outside UTC.** Most of these bugs don't show up in UTC, which is where the earlier
  remediation verified them. Run date-sensitive frontend tests with `TZ=Australia/Sydney` as
  well as `TZ=UTC`, and give backend tests a user in `Australia/Sydney`. For browser checks, set
  the browser's time zone to Australia/Sydney (Chrome DevTools → Sensors → Location).
- Items marked **[verify in browser]** need a check against a running instance.
- Keep commits small and use Conventional Commits. Tick checkboxes as tasks land.

## Decisions (confirm before starting)

The recommended option is listed first.

| # | Question | Recommended | Alternative |
|---|---|---|---|
| D1 | Where does the user's time zone come from? | Store an IANA zone on the user, prefilled from the browser at sign-up and editable. All periods, budgets and the forecast use it. | Browser sends `tz` with every request. No schema change, but results depend on the device. |
| D2 | Energy scale | Fixed −5…+5 per event, with labelled reference points in the form. | Keep free numbers and add guidance text only. |
| D3 | Actuals on recurring events | Log actuals per occurrence (new table). Needs a one-line change to `tech.md`, which lists per-occurrence overrides as out of scope. | Hide actuals for recurring series. |
| D4 | Rolling line | Rolling average, on the same scale as the bars, with empty periods counted as zero. Changes V2 requirement 1.1 ("rolling total"). | Rolling total as the V2 spec says, labelled "total" and drawn on its own axis. |
| D5 | Time load for all-day and multi-day events | All-day events count 0 h. Timed events that span midnight are split across days. | Keep charging the whole duration to the start day. |
| D6 | Google sync while it is being fixed | Turn outbound pushes off by default now (inbound only) until Phase 2 lands. Local dev has no Google client, so the risk is when a real account is connected. | Leave two-way sync on. |
| D7 | Split the dashboard into pages | In Phase 4, after the correctness work. | Now, or not at all. |

## Order and dependencies

- Phase 0 has small, independent fixes. Do it first.
- Ship 1.1 and 1.2 together. On its own, 1.2 would still leave Sydney morning events off by a day.
- 1.6 and all of Phase 2 build on the time-zone model from 1.1.
- Re-enable outbound sync (undo 0.1) only after 2.1–2.5 pass.
- 3.6's month-view default depends on 1.6.

---

## Phase 0 — Quick guardrails

- [x] **0.1 Turn outbound sync off by default** (D6)
  - Problem: saving an imported event in the event form can damage the original in Google on
    the next sync (see 2.1–2.3).
  - Change: add `SYNC_OUTBOUND_ENABLED` (default false) to `backend/app/config.py` and
    `.env.example`. Skip `_push` in `backend/app/services/sync.py` when it's off. Say "Sync
    pulls from Google only" in `frontend/components/ConnectionsManager.tsx`.
  - Acceptance: with the flag off, a sync never calls `upsert_event` or `delete_event`.
  - Tests: extend `backend/tests/test_sync_trigger.py`.

- [x] **0.2 Show readable validation errors**
  - Problem: FastAPI 422 responses return `detail` as a list. `ApiError` turns that into
    "[object Object]" (`frontend/lib/api.ts:27`). Seen when registering with `review@localhost`
    and when saving an event with End before Start.
  - Change: in `request` and `uploadFile`, join the `msg` of each `detail` item and drop
    pydantic's "Value error, " prefix. Check End ≥ Start in `EventModal.tsx` before submitting.
    Clear a form error once the user edits a field.
  - Acceptance: End before Start shows "End must be after start". An invalid email shows the
    backend's message.
  - Tests: new `__tests__/api.test.ts` covering list, string and missing `detail`; extend
    `eventmodal.test.tsx`.

- [x] **0.3 Protect the CSV export from formula injection** (security)
  - Problem: `backend/app/services/csv_export.py:48` writes titles as-is, and other people can
    set titles through Google invites. A cell starting with `=`, `+`, `-`, `@`, tab or CR runs
    as a formula when the CSV is opened in Excel or Sheets.
  - Change: prefix such text cells (title, description, tags) with `'` in `events_to_csv`.
    Strip that prefix on import so export and re-import give back the original text.
  - Tests: `test_export.py`, `test_csv_import.py`.

## Phase 1 — Numbers you can trust

- [x] **1.1 Time-zone-aware periods and recurrence** (D1). Heavy: do a short design pass first.
  - Problem:
    - Periods are UTC (`backend/app/services/aggregation.py:23` `bucket_key`,
      `forecast_summary.py:111`).
    - Recurrences expand in UTC (`recurrence.py:61-67`).
    - The UI never sends `tz`, so every event is stored as `tz="UTC"`.
    - Effect in Sydney: morning events count toward the previous day, week or month. A weekly
      09:00 meeting moves to 08:00 after DST ends on 5 Apr 2027. The calendar adds a second shift
      on top (see 1.2).
  - Change:
    - Add the user's time zone per D1: a column on `users` with an Alembic migration, a field
      on `/auth/me`, and a way to set it.
    - Events: the event form sends the browser's zone on create and keeps the existing `tz` on
      edit.
    - Recurrence: expand with `dtstart` in the event's zone so DST is handled, then convert to
      UTC. EXDATEs stay stored as UTC instants.
    - Grouping: bucket day, week, month and year, and compute forecast boundaries, in the
      user's zone. A week starts Monday 00:00 local. Period keys keep their current format
      (`YYYY-MM-DD`, `YYYY-MM`, `YYYY`) but now mean local dates.
    - Data migration: set `tz` to the user's zone for existing UI-created events still on
      `UTC`. Leave events from sync, and CSV rows that carry an explicit zone.
    - Remove the "known limitation" comments in `frontend/lib/datetime.ts` and
      `frontend/lib/intensity.ts`.
  - Acceptance:
    - For a user in Australia/Sydney, a Monday 09:00 event counts on Monday and in that week.
    - A weekly 09:00 series stays at 09:00 across both DST changes.
    - Budgets and the forecast use local weeks.
    - **[verify in browser]**
  - Tests: bucketing at 00:30, 09:00 and 23:30 local in Australia/Sydney and America/Chicago,
    including DST weeks; forecast boundaries; recurrence across both DST transitions.

- [x] **1.2 Calendar cells look up their own local date**
  - Problem: `dateKey` (`frontend/lib/intensity.ts:29`) uses `toISOString()` of the cell's
    local midnight. East of UTC that is the previous date, so every cell shows the previous
    day's total. In the walkthrough, the Wednesday workshop coloured Thursday and Saturday's
    dinner coloured Sunday.
  - Change: build the key from the local year, month and day. Ship together with 1.1.
  - Tests: run `calendar-intensity.test.ts` and `calendarview.test.tsx` under
    `TZ=Australia/Sydney` and `TZ=America/Chicago`.

- [x] **1.3 Start calendar weeks on Monday**
  - Problem: FullCalendar defaults to Sunday, while weekly totals and budgets run Monday to
    Sunday.
  - Change: set `firstDay={1}` in `frontend/components/CalendarView.tsx`, or derive it from the
    user's locale if D1 adds a settings screen.

- [x] **1.4 Correct actuals and variance** (D3)
  - Problem:
    - Costs are stored once for the whole series, and `_Accumulator.add` (`aggregation.py:55-64`)
      copies a logged actual onto every occurrence, including future ones. In the walkthrough,
      actual energy 4.0 appeared on every week up to 18 Jan 2027.
    - Variance subtracts the estimates of events that have no actual (`aggregation.py:77`).
      The walkthrough showed +21.0 for "work" when the true figure was +10.
  - Change:
    - Per D3, either add an `occurrence_actuals` table keyed by
      `(event_id, occurrence_start, resource)` and have the form log against the clicked
      occurrence, or hide actuals for recurring series.
    - Either way, compute variance only over events that have actuals, and never attach
      actuals to future occurrences.
    - With per-occurrence actuals, calibration counts one sample per occurrence.
  - Acceptance: logging an actual on one occurrence changes only that week. Tag variance equals
    Σ(actual − estimate) over events with actuals.
  - Tests: `test_variance.py`, `test_actuals.py`, `test_calibration.py`.

- [x] **1.5 Rolling line: fill empty periods and label it correctly** (D4)
  - Problem: the chart label says "rolling avg (last 3 weeks)" (`LoadView.tsx:141`), but
    `apply_rolling` (`aggregation.py:133`) sums the last N periods that have events. In the
    walkthrough, weekly values of 5, 7, 2, 2, 2 drew a line of 5, 12, 14, 11, 6. The chart also
    leaves out empty periods, so its x-axis skips weeks.
  - Change: in the aggregates endpoint, fill every period in the requested window, using zeros
    where there are no events. Compute the rolling value per D4 over consecutive periods. Make
    the label, hint, tooltip and screen-reader table agree.
  - Tests: `test_rolling.py` (gaps, window edges); `loadview.test.tsx` (label).

- [x] **1.6 All-day and multi-day events** (D5)
  - Problem: the calendar and the aggregates both ignore `all_day`, and the event form has no
    all-day option. A Google all-day leave from 21 to 24 Dec is imported as UTC midnight
    (`google.py:285` `_parse_dt`). It then shows as starting at 11:00 and adds 72 h to its first
    day.
  - Change: add an all-day toggle in `EventModal.tsx`. Add `all_day` to `OccurrenceOut` and pass
    `allDay` to FullCalendar. Store all-day events as local dates in the user's zone. Apply the
    D5 time rules in `aggregation.py`.
  - Tests: aggregation of all-day and overnight events; the Google parser on date-only events
    in a non-UTC zone.

- [x] **1.7 A forecast that works from day one**
  - Problem:
    - The forecast starts at the next full UTC week or day (`forecast_summary.py:111`), so
      "this week" and "today" never appear.
    - The baseline averages the 8 periods before next Monday. That includes the rest of the
      current week, and it divides by 8 even for a brand-new user. As a result every week
      reads "heavy"; in the walkthrough, a week with only a 30-minute standup was
      "Energy heavy".
    - With no history at all, tiles read "Time unavailable".
    - Tiles show raw keys such as `2026-11-02`.
  - Change:
    - Include the current period, counting scheduled load from now on.
    - Build the baseline only from complete past periods, and only once there is enough
      history, for example at least 4 periods since the first event. Until then, show a
      neutral "Building your baseline" state.
    - Replace "unavailable" with wording that can't be read as "no time left".
    - Format tile labels with `formatPeriod` ("wk of 2 Nov").
  - Tests: `test_forecast_summary.py`, `forecastsummarypanel.test.tsx`.

## Phase 2 — Google sync safety (heavy: design pass first)

- [x] **2.1 The event form keeps the fields it doesn't edit**
  - Problem:
    - The form sends only title, times, recurrence rule, costs and tags
      (`EventModal.tsx:167`).
    - The update replaces the whole event (`backend/app/services/events.py:95-112`), so a save
      clears `description`, sets `all_day` to false and sets `tz` to UTC.
    - The repeat editor only parses FREQ, INTERVAL, COUNT and UNTIL
      (`frontend/lib/rrule.ts:44-56`). "Every weekday" is saved as plain weekly, and the
      series' cancelled dates are cleared.
  - Change:
    - Show and edit the description.
    - Keep `all_day` and `tz` unchanged unless the user changes them.
    - Show rules the editor can't represent as "Custom repeat (from Google)", and send the
      original string back unless the user changes the recurrence.
    - In the backend, treat fields omitted from an update as unchanged (`model_fields_set`).
  - Tests: form round trip with a BYDAY rule and a description; a backend update with omitted
    fields.

- [x] **2.2 Patch Google events instead of replacing them**
  - Problem: `upsert_event` sends a PUT with a stripped-down event (`google.py:146`). Google's
    update call replaces the entire event, so attendees, location, conferencing and reminders
    would be cleared.
  - Change: use `events.patch` with only the fields Capaveo manages. Skip and report events
    where the user isn't the organizer.
  - Tests: `test_google_provider.py` asserts a PATCH request and its payload fields.

- [x] **2.3 Handle single-occurrence changes and time-zone EXDATEs**
  - Problem:
    - Google returns moved or cancelled occurrences as separate items carrying
      `recurringEventId` and `originalStartTime`.
    - Capaveo imports a moved occurrence as an extra event, so it counts twice. It drops a
      cancelled one as a delete of an unknown event (`sync.py:179`), so the occurrence stays.
    - `EXDATE;TZID=Australia/Sydney:…` is read as UTC (`google.py:304`).
    - Capaveo pushes its own EXDATEs as ISO strings (`EXDATE:2026-11-09T22:00:00+00:00`),
      which isn't valid iCalendar (RFC 5545) syntax.
  - Change:
    - A cancelled occurrence becomes an EXDATE on the linked series.
    - A moved occurrence becomes a linked override: an EXDATE on the series plus a standalone
      event tied to the occurrence's id.
    - Parse TZID EXDATEs in their zone.
    - Emit `EXDATE;TZID=<tz>:YYYYMMDDTHHMMSS`, or UTC `…Z`.
  - Tests: inbound fixtures for cancelled and moved occurrences in Australia/Sydney; the
    outbound EXDATE format.

- [x] **2.4 Push only what the user expects**
  - Problem:
    - The first sync pushes every existing Capaveo event into the primary Google calendar
      (`sync.py:375`), including private ones.
    - A second connected Google account receives the first account's events.
    - Disconnecting keeps the events but deletes the links to their Google copies
      (`calendar_sync.py:140`), so reconnecting duplicates everything on both sides.
  - Change:
    - On first connect, ask whether to copy existing events to Google. Default: no.
    - Never push events that came from another connection.
    - On disconnect, offer "keep imported events" or "remove them". Keep the Google event ids,
      so a reconnect re-links events instead of duplicating them.
  - Tests: two-connection and disconnect/reconnect scenarios in `test_sync_outbound.py` and
    `test_sync_inbound.py`.

- [x] **2.5 One bad event shouldn't stop a sync**
  - Problem: any failed push aborts the run and rolls it back, including changes already pulled
    from Google. The UI says "failed to push event" without naming the event.
  - Change: skip failed events and report each one's title and reason in the sync summary.
    Abort only on credential errors.
  - Tests: `test_sync_trigger.py`.

- [x] **2.6 Connect flow and setup docs**
  - Problem:
    - After Google consent, the browser ends up on raw JSON at `/sync/google/callback`
      (`calendar_sync.py:86-136`).
    - "Connect Google Calendar" is shown even without a client ID, and leads to Google's
      "Missing required parameter: client_id" page.
    - The README has no setup steps.
  - Change: redirect the callback to the dashboard with a success or error message. Expose
    whether Google is configured, and hide or disable the button when it isn't. Add a README
    section on creating the OAuth client. **[verify in browser]**

- [x] **2.7 Ignore declined events**
  - Change: skip events where the user's attendee status is declined. In the design pass,
    decide whether events marked "free" (`transparency: transparent`) count as time.

## Phase 3 — Broken flows

- [x] **3.1 Calendar navigation keeps its place, and the year view loads the whole year**
  - Problem:
    - Moving past the loaded range replaces FullCalendar with a spinner
      (`CalendarView.tsx:194`), and it then reloads at the current month. In the walkthrough,
      pressing › from November landed on October.
    - The fetch range is built around the view's start date (`windowAround`,
      `CalendarView.tsx:28`). The 2026 year view therefore loaded Nov 2025 to Apr 2026 and
      showed no events.
  - Change: keep showing previous data while new data loads (`placeholderData:
    keepPreviousData` in `useOccurrences` and `useAggregates`). Never unmount FullCalendar.
    Fetch the visible range, plus some padding, from `datesSet`.
  - **[verify in browser]**: page forward 6 months; the year view shows Oct–Dec events.

- [x] **3.2 Logging back in after logging out**
  - Problem:
    - After logout, the cached session is `null`. On login, `invalidateQueries` doesn't
      refetch it, because nothing on the login page uses it (`frontend/lib/auth.tsx:30`).
    - `AuthGuard` (`AuthGuard.tsx:15`) then redirects back to login before the refetch
      finishes.
    - Result: the first successful login lands on an empty login form; the second works.
  - Change: write the user into `["session"]` on login, or await `refetchQueries`, before
    navigating. In `AuthGuard`, treat a `null` session that is still being fetched as loading.
  - Tests: in `auth-logout.test.tsx`, log out → log in → reach the dashboard with one query
    client.

- [x] **3.3 Refresh every panel that depends on events and tags**
  - Problem: `invalidateEventData` (`frontend/lib/events.ts:55`) and the tag and sync
    invalidations skip `people-load` and `calibration`. In the walkthrough, marking a tag as
    people and logging an actual didn't update those panels until a reload.
  - Change: one shared invalidation helper, used by event, tag, sync and import mutations.
  - Tests: a mutation test asserting that both query keys are invalidated.

- [x] **3.4 One visible date range**
  - Problem:
    - "Today" with a 1-month range shows last month (`frontend/lib/dateRange.tsx:49,69`).
    - The panels follow the first day shown in the calendar grid (`CalendarView.tsx:209`),
      which is usually in the previous month.
    - "Go to" also resets to that first grid day (`CalendarView.tsx:206`).
    - Panels never show which dates they cover.
    - Two separate controls change the same range.
  - Change:
    - Anchor the range on `view.currentStart`.
    - Make "Today" include today for every range length.
    - Show the dates, e.g. "1 Oct – 31 Dec 2026", in each panel header.
    - Use a single range control.
    - Keep the date the user picked in "Go to".

- [x] **3.5 Editing recurring events**
  - Problem: opening the 9 Nov occurrence shows 2 Nov. The note that edits apply to the whole
    series is hidden on exactly that path (`EventModal.tsx:411`). Moving the series start
    silently brings back cancelled dates (`events.py:100`). "Delete this occurrence" opens a
    dialog titled "Cancel this occurrence?" whose buttons are "Cancel" and "Cancel occurrence".
  - Change:
    - Always show the series note, together with "You opened Mon 9 Nov".
    - When the start or the rule changes, shift cancelled dates along with the series, or ask
      before dropping them.
    - Use one verb for the occurrence action, e.g. "Remove this date" / "Keep it".

- [x] **3.6 Create events from a selection**
  - Problem: in week view, dragging across a time range highlights it and does nothing,
    because `selectable` is set without a `select` handler. Clicking a day in month view
    creates an event from 00:00 to 01:00.
  - Change: `select` opens the event form with the selected range. A month-view click defaults
    to all-day (after 1.6), or to 09:00–10:00.

- [x] **3.7 Budgets you can see and edit**
  - Problem:
    - The calendar only checks day budgets, but the budget form defaults to week. In the
      walkthrough, "energy ≤ 4.00 / week" put no markers on the calendar, while the chart
      reported 2 weeks over budget.
    - There's no way to edit a budget in the UI, although the API supports it.
    - Limits show unformatted.
    - Deleting a tag deletes its budgets (the foreign key cascades), but the warning says
      they'll be "orphaned".
  - Change: mark week and month breaches on the calendar (for example on the week row), or
    correct the panel text. Add inline editing. Format limits with units. Fix the warning text.

- [x] **3.8 Contain panel failures**
  - Problem: the only error boundary wraps the whole app (`frontend/lib/providers.tsx:28`).
    Right after registration, one failed code-chunk load blanked the entire dashboard.
  - Change: wrap each dynamically loaded panel in its own error boundary with a retry.

- [x] **3.9 Handle an expired session**
  - Problem: after the 24-hour cookie expires, panels show "Couldn't load…" with a Retry button
    that can't succeed.
  - Change: on any 401, clear the session and redirect to login with "Your session expired".

## Phase 4 — Layout and polish

- [x] **4.1 Make the month-view colour fill the cell.** The overlay is 24×26 px because it
  renders inside `.fc-daygrid-day-number` (`frontend/app/globals.css:228`). Render it in the day
  frame instead (for example `dayCellClassNames` plus a CSS variable), so month and week views
  match. **[verify in browser]**
- [x] **4.2 Fix the event form layout.** The End field overflows the dialog. The "Repeats"
  checkbox sits mid-box with its label at the far right. "Add tag" wraps onto two lines. On a
  1366×768 screen the dialog is 906 px tall, so add a sticky action bar. Energy entered as 2
  shows as "2.00".
- [x] **4.3 Fix the phone layout.** The page scrolls 50 px sideways, because a screen-reader-only
  table (`table.sr-only`) is 400 px wide (`globals.css:249`). Month-view events are cut to
  "8a Y"; use a list view on narrow screens. Stop the page behind the dialog from scrolling.
- [x] **4.4 Tags.** Add rename and a colour picker. Give new tags distinct colours; today every
  tag is `#888888`. Colour the people chart by draining or restorative.
- [x] **4.5 Dashboard structure** (D7). Split it into Calendar, Insights and Settings, and add a
  first-run guide: add events → set energy → set a budget.

## Phase 5 — Product

- [x] **5.1 Energy scale** (D2). Show the range and reference points in the form, validate in
  `CostIn`, and plan how to migrate existing out-of-range values.
- [x] **5.2 Default costs per tag.** Default energy and money per tag, applied to new and synced
  events, so a synced calendar doesn't arrive with no costs.
- [x] **5.3 Drain and recovery.** Show total draining and total restorative energy next to the
  net figure in the load and forecast views.
- [x] **5.4 Sustainable level.** Let the user set a sustainable weekly energy level, used instead
  of the recent average when there's no budget.

## Phase 6 — Docs, account, data

- [x] **6.1 README.** Cover current features (budgets, rolling load, sync, CSV import, forecast,
  people and calibration panels), how to run the app, and Google setup.
- [x] **6.2 Account basics.** Change password, and delete the account with all its data.
  Password reset by email needs an email provider, so defer it unless wanted.
- [x] **6.3 CSV as a backup.** Export cancelled dates, tag kinds and colours, and budgets. Make
  import idempotent with a stable id column, so re-importing doesn't duplicate events.
- [x] **6.4 Currency.** A per-user currency instead of hard-coded USD
  (`frontend/lib/format.ts`).
- [x] **6.5 Regression net.** In CI, run date-sensitive tests under both `TZ=Australia/Sydney`
  and `TZ=UTC`. Add a short browser smoke checklist: register, create events in Sydney time,
  check calendar colours and the forecast, page forward 6 months, open the year view, then
  log out and back in.
