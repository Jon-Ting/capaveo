"use client";

import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin from "@fullcalendar/interaction";
import multiMonthPlugin from "@fullcalendar/multimonth";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { useMemo, useRef, useState } from "react";

import { RESOURCE_LABELS, useAggregates } from "../lib/aggregates";
import { useOccurrences } from "../lib/events";
import { dateKey, dayIntensityColors, legendStops, maxAbs } from "../lib/intensity";
import type { Occurrence, ResourceKey } from "../lib/types";
import { EventModal } from "./EventModal";

// A wide default window so switching views rarely needs a refetch.
function windowAround(date: Date) {
  const start = new Date(date.getFullYear(), date.getMonth() - 2, 1);
  const end = new Date(date.getFullYear(), date.getMonth() + 4, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

function defaultWindow() {
  return windowAround(new Date());
}

/** Local date -> value for an <input type="date"> (yyyy-mm-dd). */
function dateInputValue(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

interface ModalState {
  eventId: string | null;
  initialStart?: string;
}

export function CalendarView() {
  const calendarRef = useRef<FullCalendar>(null);
  const [win, setWin] = useState(defaultWindow);
  // The date the picker is set to; also the date the calendar jumps to.
  const [pickedDate, setPickedDate] = useState(() => dateInputValue(new Date()));
  const [resource, setResource] = useState<ResourceKey>("energy");
  // Money-bias: color by money regardless of the selected resource. Remember the
  // prior resource so unchecking restores it.
  const [moneyBias, setMoneyBias] = useState(false);
  const priorResource = useRef<ResourceKey>("energy");
  const activeResource: ResourceKey = moneyBias ? "money" : resource;

  const toggleMoneyBias = (on: boolean) => {
    setMoneyBias(on);
    if (on) {
      priorResource.current = resource;
      setResource("money");
    } else {
      setResource(priorResource.current);
    }
  };

  // Jump the calendar to the picked date. The window is extended by datesSet,
  // which fires with the resulting visible range.
  const jumpToDate = (value: string) => {
    setPickedDate(value);
    if (!value) return;
    calendarRef.current?.getApi().gotoDate(new Date(`${value}T00:00:00`));
  };

  const { data: occurrences, isLoading } = useOccurrences(win.start, win.end);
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

  const calendarEvents = useMemo(
    () =>
      (occurrences ?? []).map((o: Occurrence) => ({
        id: `${o.event_id}:${o.start_at}`,
        title: o.is_recurring ? `\u21BB ${o.title}` : o.title, // ↻ recurrence badge
        start: o.start_at,
        end: o.end_at,
        extendedProps: { eventId: o.event_id },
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
              value={resource}
              disabled={moneyBias}
              onChange={(e) => setResource(e.target.value as ResourceKey)}
            >
              {(Object.keys(RESOURCE_LABELS) as ResourceKey[]).map((key) => (
                <option key={key} value={key}>
                  {RESOURCE_LABELS[key]}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            <input
              type="checkbox"
              checked={moneyBias}
              onChange={(e) => toggleMoneyBias(e.target.checked)}
            />
            Money bias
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
        <p>Loading events…</p>
      ) : (
        <FullCalendar
          ref={calendarRef}
          plugins={[dayGridPlugin, timeGridPlugin, multiMonthPlugin, interactionPlugin]}
          initialView="dayGridMonth"
          datesSet={(arg) => {
            // Keep the picker in sync and extend the fetch window when the user
            // navigates (prev/next/today/view switch) past the loaded range.
            setPickedDate(dateInputValue(arg.start));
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
          dayCellDidMount={({ date, el }) => {
            const key = dateKey(date);
            el.style.backgroundColor = dayColors.get(key) ?? "";
            const breachedTags = breachedDays.get(key);
            if (breachedTags) {
              // Flag an over-budget day with a red inset border.
              el.style.boxShadow = "inset 0 0 0 2px #d33333";
              el.title = `Over budget: ${breachedTags.join(", ")}`;
            }
          }}
          dateClick={(info) => setModal({ eventId: null, initialStart: info.date.toISOString() })}
          eventClick={(info) =>
            setModal({ eventId: info.event.extendedProps.eventId as string })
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
              style={{ background: stop.color === "transparent" ? "#eee" : stop.color }}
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
          onClose={() => setModal(null)}
        />
      )}
    </div>
  );
}
