"use client";

import type { DayCellContentArg } from "@fullcalendar/core";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin from "@fullcalendar/interaction";
import listPlugin from "@fullcalendar/list";
import multiMonthPlugin from "@fullcalendar/multimonth";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { RESOURCE_LABELS, useAggregates } from "../lib/aggregates";
import { useDateRange } from "../lib/dateRange";
import { localDateKey } from "../lib/datetime";
import { useOccurrences } from "../lib/events";
import {
  amountFor,
  dayIntensityColors,
  legendStops,
  maxAbs,
  swatchColor,
} from "../lib/intensity";
import type { Occurrence, ResourceKey } from "../lib/types";
import { EventModal } from "./EventModal";
import { Loading } from "./Loading";
import { QueryError } from "./QueryState";

// Fetch window covering a view's whole visible range plus two months of padding
// each side, so paging within the padding rarely refetches. Must wrap the full
// [start, end) range: the year view spans ~12 months, so padding around only its
// start date would miss the back half of the year (and show no events).
function windowAround(rangeStart: Date, rangeEnd: Date) {
  const start = new Date(rangeStart.getFullYear(), rangeStart.getMonth() - 2, 1);
  const end = new Date(rangeEnd.getFullYear(), rangeEnd.getMonth() + 2, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

function defaultWindow() {
  const now = new Date();
  const monthStart = new Date(now.getFullYear(), now.getMonth(), 1);
  const monthEnd = new Date(now.getFullYear(), now.getMonth() + 1, 1);
  return windowAround(monthStart, monthEnd);
}

interface ModalState {
  eventId: string | null;
  initialStart?: string;
  initialEnd?: string;
  initialAllDay?: boolean;
  // Start of the specific occurrence clicked, so a single one can be cancelled.
  occurrenceStart?: string;
}

// A 7-column month grid gives a phone ~45px per day, which clips event titles to
// "8a Y". Below this width we show a readable list view instead of the month grid.
const NARROW_QUERY = "(max-width: 600px)";

function useNarrowScreen() {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return; // jsdom / SSR: treat as wide
    const mql = window.matchMedia(NARROW_QUERY);
    setNarrow(mql.matches);
    const onChange = (e: MediaQueryListEvent) => setNarrow(e.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);
  return narrow;
}

export function CalendarView() {
  const calendarRef = useRef<FullCalendar>(null);
  const narrow = useNarrowScreen();
  const { setWindow: setSharedWindow } = useDateRange();
  const [win, setWin] = useState(defaultWindow);
  // The date the picker is set to; also the date the calendar jumps to.
  const [pickedDate, setPickedDate] = useState(() => localDateKey(new Date()));
  // The "Color by" select is the single control governing calendar coloring.
  const [activeResource, setActiveResource] = useState<ResourceKey>("energy");

  // Jump the calendar to the picked date. The window is extended by datesSet,
  // which fires with the resulting visible range. datesSet never overwrites
  // pickedDate, so the exact day the user chose here stays in the picker.
  const jumpToDate = (value: string) => {
    setPickedDate(value);
    if (!value) return;
    calendarRef.current?.getApi().gotoDate(new Date(`${value}T00:00:00`));
  };

  // initialView is read once at mount, so switch the live view when the screen
  // crosses the narrow breakpoint: the clip-prone month grid becomes a list and
  // back. Leaves day/week views (readable at any width) untouched.
  useEffect(() => {
    const api = calendarRef.current?.getApi();
    if (!api) return;
    const view = api.view.type;
    if (narrow && (view === "dayGridMonth" || view === "multiMonthYear")) {
      api.changeView("listMonth");
    } else if (!narrow && view === "listMonth") {
      api.changeView("dayGridMonth");
    }
  }, [narrow]);

  const {
    data: occurrences,
    isLoading,
    isError,
    isFetching,
    refetch,
  } = useOccurrences(win.start, win.end);
  const { data: buckets } = useAggregates(win.start, win.end, "day", false, null, true);
  const [modal, setModal] = useState<ModalState | null>(null);

  const dayColors = useMemo(
    () => dayIntensityColors(buckets ?? [], activeResource),
    [buckets, activeResource]
  );
  const max = useMemo(
    () => maxAbs(buckets ?? [], activeResource),
    [buckets, activeResource]
  );

  // Per-day load value for the active resource, so each cell can carry a text
  // label (aria) with the numeric load — perceivable without the color tint.
  const dayValues = useMemo(() => {
    const map = new Map<string, number>();
    for (const b of buckets ?? []) map.set(b.period, amountFor(b, activeResource));
    return map;
  }, [buckets, activeResource]);

  // Day keys whose load breaches any budget (global or tag-scoped) for the resource.
  const breachedDays = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const b of buckets ?? []) {
      const tags = (b.breaches ?? [])
        .filter((m) => m.resource_key === activeResource)
        .map((m) => m.tag ?? "overall");
      if (tags.length) map.set(b.period, tags);
    }
    return map;
  }, [buckets, activeResource]);

  // Paint the day-cell tint + breach marker declaratively via a render prop.
  // dayCellDidMount only fired once per cell mount, so switching the resource or
  // receiving late-arriving aggregates recomputed the colors but never repainted
  // already-mounted cells. A dayCellContent render prop recomputes on every
  // render; its deps change FullCalendar's option identity so it re-runs when the
  // colors or breaches change (no navigation / remount needed).
  const renderDayCell = useCallback(
    (arg: DayCellContentArg) => {
      // Day periods are local dates; arg.date is the cell's local midnight.
      const key = localDateKey(arg.date);
      const color = dayColors.get(key);
      const breachedTags = breachedDays.get(key);
      const value = dayValues.get(key);
      const tinted = !!color && color !== "transparent";
      const reason = breachedTags ? `Over budget: ${breachedTags.join(", ")}` : null;
      // A per-day text label carrying the load value + breach state, so the
      // day's intensity is perceivable without the color tint (WCAG 1.4.1) and
      // available to screen readers / touch (not just a mouse-hover title).
      const loadLabel =
        value !== undefined
          ? `${RESOURCE_LABELS[activeResource]} load ${value.toFixed(1)}` +
            (reason ? `, ${reason.toLowerCase()}` : "")
          : reason
            ? reason
            : null;
      return (
        <>
          {(tinted || reason) && (
            <div
              className={`day-intensity${reason ? " day-intensity--breach" : ""}`}
              style={tinted ? { backgroundColor: color } : undefined}
              data-date={key}
              aria-hidden="true"
            />
          )}
          <span
            className="fc-daygrid-day-number day-number"
            aria-label={loadLabel ? `${arg.dayNumberText}. ${loadLabel}` : undefined}
          >
            {arg.dayNumberText}
          </span>
          {reason && (
            <span className="day-breach" title={reason}>
              <span aria-hidden="true">⚠</span>
              <span className="sr-only">{reason}</span>
            </span>
          )}
        </>
      );
    },
    [dayColors, breachedDays, dayValues, activeResource]
  );

  const calendarEvents = useMemo(
    () =>
      (occurrences ?? []).map((o: Occurrence) => ({
        id: `${o.event_id}:${o.start_at}`,
        title: o.is_recurring ? `\u21BB ${o.title}` : o.title, // ↻ recurrence badge
        start: o.start_at,
        end: o.end_at,
        // All-day events render on the day row; FullCalendar ignores the time
        // component, so a leave day shows on its date rather than at a wall time.
        allDay: o.all_day,
        extendedProps: { eventId: o.event_id, occurrenceStart: o.start_at },
      })),
    [occurrences]
  );

  return (
    <div className="card">
      <div className="load-header">
        <h2 style={{ margin: 0 }}>Calendar</h2>
        <div className="load-controls">
          <label className="inline-label">
            Color by
            <select
              value={activeResource}
              onChange={(e) => setActiveResource(e.target.value as ResourceKey)}
            >
              {(Object.keys(RESOURCE_LABELS) as ResourceKey[]).map((key) => (
                <option key={key} value={key}>
                  {RESOURCE_LABELS[key]}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            Go to
            <input
              type="date"
              value={pickedDate}
              onChange={(e) => jumpToDate(e.target.value)}
            />
          </label>
          <button onClick={() => setModal({ eventId: null })}>+ New event</button>
        </div>
      </div>
      {/* FullCalendar stays mounted across navigation and refetches; loading and
          error states render as non-blocking overlays so paging never unmounts it
          (which would snap the view back to the current month). */}
      <div className="calendar-shell">
        {isError ? (
          <QueryError message="Couldn't load your events." onRetry={refetch} />
        ) : (
          <>
            {isLoading && <Loading />}
            {!isLoading && isFetching && (
              <div className="calendar-refetching" role="status" aria-live="polite">
                <span className="sr-only">Loading events…</span>
              </div>
            )}
            <FullCalendar
              ref={calendarRef}
              plugins={[
                dayGridPlugin,
                timeGridPlugin,
                multiMonthPlugin,
                listPlugin,
                interactionPlugin,
              ]}
              // On a phone the month grid clips titles, so default to the list view.
              initialView={narrow ? "listMonth" : "dayGridMonth"}
              // Weeks run Monday to Sunday, like the backend's weekly totals and
              // budgets (bucket_key in services/aggregation.py), whatever the locale.
              firstDay={1}
              datesSet={(arg) => {
                // Move the shared analytics range to the view's current period
                // (the month/week/day on screen), not arg.start/arg.end — those
                // are the padded grid, whose first cell is usually in the previous
                // month. currentStart/currentEnd are the actual visible period, so
                // the panels report on exactly what the calendar shows, and "today"
                // (the calendar's Today button) always lands inside it.
                setSharedWindow(
                  arg.view.currentStart.toISOString(),
                  arg.view.currentEnd.toISOString()
                );
                // Extend the fetch window (padded grid + padding) when the user
                // navigates past the loaded range. The picker is left as the user
                // set it so "Go to" keeps the chosen date.
                setWin((prev) => {
                  const startIso = arg.start.toISOString();
                  const endIso = arg.end.toISOString();
                  // Already inside the loaded window (e.g. paging within padding): keep it.
                  if (startIso >= prev.start && endIso <= prev.end) return prev;
                  // Otherwise refetch a window wrapping the whole visible range + padding.
                  return windowAround(arg.start, arg.end);
                });
              }}
              // Narrow screens swap the grid month/year buttons for a readable list;
              // wide screens keep the full grid of views.
              headerToolbar={{
                left: "prev,next today",
                center: "title",
                right: narrow
                  ? "timeGridDay,timeGridWeek,listMonth"
                  : "timeGridDay,timeGridWeek,dayGridMonth,multiMonthYear",
              }}
              events={calendarEvents}
              selectable
              dayCellContent={renderDayCell}
              // A drag (week/day view) or a day click (month view) opens the form
              // pre-filled with the selected range. Month-view clicks arrive as
              // all-day selections; timed drags carry their exact start/end.
              select={(info) =>
                setModal({
                  eventId: null,
                  initialStart: info.start.toISOString(),
                  initialEnd: info.end.toISOString(),
                  initialAllDay: info.allDay,
                })
              }
              eventClick={(info) =>
                setModal({
                  eventId: info.event.extendedProps.eventId as string,
                  occurrenceStart: info.event.extendedProps.occurrenceStart as string,
                })
              }
              height="auto"
            />
          </>
        )}
      </div>
      <div
        className="legend"
        aria-label={`${RESOURCE_LABELS[activeResource]} calendar intensity legend`}
      >
        {legendStops(Math.round(max), activeResource).map((stop) => (
          <span key={stop.label} className="legend-item">
            <span
              className="legend-swatch"
              style={{ background: swatchColor(stop.color) }}
            />
            {stop.label}
          </span>
        ))}
        <span className="legend-note">scaled to this calendar window</span>
      </div>
      {modal && (
        <EventModal
          eventId={modal.eventId}
          initialStart={modal.initialStart}
          initialEnd={modal.initialEnd}
          initialAllDay={modal.initialAllDay}
          occurrenceStart={modal.occurrenceStart}
          onClose={() => setModal(null)}
        />
      )}
    </div>
  );
}
