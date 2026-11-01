"use client";

import type { DayCellContentArg } from "@fullcalendar/core";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin from "@fullcalendar/interaction";
import multiMonthPlugin from "@fullcalendar/multimonth";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { useCallback, useMemo, useRef, useState } from "react";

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

// A wide default window so switching views rarely needs a refetch.
function windowAround(date: Date) {
  const start = new Date(date.getFullYear(), date.getMonth() - 2, 1);
  const end = new Date(date.getFullYear(), date.getMonth() + 4, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

function defaultWindow() {
  return windowAround(new Date());
}

interface ModalState {
  eventId: string | null;
  initialStart?: string;
  // Start of the specific occurrence clicked, so a single one can be cancelled.
  occurrenceStart?: string;
}

export function CalendarView() {
  const calendarRef = useRef<FullCalendar>(null);
  const { setWindow: setSharedWindow } = useDateRange();
  const [win, setWin] = useState(defaultWindow);
  // The date the picker is set to; also the date the calendar jumps to.
  const [pickedDate, setPickedDate] = useState(() => localDateKey(new Date()));
  // The "Color by" select is the single control governing calendar coloring.
  const [activeResource, setActiveResource] = useState<ResourceKey>("energy");

  // Jump the calendar to the picked date. The window is extended by datesSet,
  // which fires with the resulting visible range.
  const jumpToDate = (value: string) => {
    setPickedDate(value);
    if (!value) return;
    calendarRef.current?.getApi().gotoDate(new Date(`${value}T00:00:00`));
  };

  const { data: occurrences, isLoading, isError, refetch } = useOccurrences(win.start, win.end);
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
      {isLoading ? (
        <Loading />
      ) : isError ? (
        <QueryError message="Couldn't load your events." onRetry={refetch} />
      ) : (
        <FullCalendar
          ref={calendarRef}
          plugins={[dayGridPlugin, timeGridPlugin, multiMonthPlugin, interactionPlugin]}
          initialView="dayGridMonth"
          // Weeks run Monday to Sunday, like the backend's weekly totals and
          // budgets (bucket_key in services/aggregation.py), whatever the locale.
          firstDay={1}
          datesSet={(arg) => {
            // Keep the picker in sync and extend the fetch window when the user
            // navigates (prev/next/today/view switch) past the loaded range.
            setPickedDate(localDateKey(arg.start));
            // Move the shared range to follow the calendar so the analytics panels
            // report on the period the user is looking at.
            setSharedWindow(arg.start.toISOString(), arg.end.toISOString());
            setWin((prev) => {
              const startIso = arg.start.toISOString();
              const endIso = arg.end.toISOString();
              if (startIso >= prev.start && endIso <= prev.end) return prev;
              return windowAround(arg.start);
            });
          }}
          headerToolbar={{
            left: "prev,next today",
            center: "title",
            right: "timeGridDay,timeGridWeek,dayGridMonth,multiMonthYear",
          }}
          events={calendarEvents}
          selectable
          dayCellContent={renderDayCell}
          dateClick={(info) => setModal({ eventId: null, initialStart: info.date.toISOString() })}
          eventClick={(info) =>
            setModal({
              eventId: info.event.extendedProps.eventId as string,
              occurrenceStart: info.event.extendedProps.occurrenceStart as string,
            })
          }
          height="auto"
        />
      )}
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
          occurrenceStart={modal.occurrenceStart}
          onClose={() => setModal(null)}
        />
      )}
    </div>
  );
}
