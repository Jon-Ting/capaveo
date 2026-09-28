"use client";

import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin from "@fullcalendar/interaction";
import multiMonthPlugin from "@fullcalendar/multimonth";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { useMemo, useState } from "react";

import { RESOURCE_LABELS, useAggregates } from "../lib/aggregates";
import { useOccurrences } from "../lib/events";
import { dateKey, dayIntensityColors, legendStops, maxAbs } from "../lib/intensity";
import type { Occurrence, ResourceKey } from "../lib/types";
import { EventModal } from "./EventModal";

// A wide default window so switching views rarely needs a refetch.
function defaultWindow() {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth() - 2, 1);
  const end = new Date(now.getFullYear(), now.getMonth() + 4, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

interface ModalState {
  eventId: string | null;
  initialStart?: string;
}

export function CalendarView() {
  const [win] = useState(defaultWindow);
  const [resource, setResource] = useState<ResourceKey>("energy");
  const { data: occurrences, isLoading } = useOccurrences(win.start, win.end);
  const { data: buckets } = useAggregates(win.start, win.end, "day", false, null, true);
  const [modal, setModal] = useState<ModalState | null>(null);

  const dayColors = useMemo(
    () => dayIntensityColors(buckets ?? [], resource),
    [buckets, resource]
  );
  const max = useMemo(() => maxAbs(buckets ?? [], resource), [buckets, resource]);

  // Day keys whose load breaches any budget (global or tag-scoped) for the resource.
  const breachedDays = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const b of buckets ?? []) {
      const tags = (b.breaches ?? [])
        .filter((m) => m.resource_key === resource)
        .map((m) => m.tag ?? "overall");
      if (tags.length) map.set(b.period, tags);
    }
    return map;
  }, [buckets, resource]);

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
              onChange={(e) => setResource(e.target.value as ResourceKey)}
            >
              {(Object.keys(RESOURCE_LABELS) as ResourceKey[]).map((key) => (
                <option key={key} value={key}>
                  {RESOURCE_LABELS[key]}
                </option>
              ))}
            </select>
          </label>
          <button onClick={() => setModal({ eventId: null })}>+ New event</button>
        </div>
      </div>
      {isLoading ? (
        <p>Loading events…</p>
      ) : (
        <FullCalendar
          plugins={[dayGridPlugin, timeGridPlugin, multiMonthPlugin, interactionPlugin]}
          initialView="dayGridMonth"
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
      <div className="legend" aria-label={`${RESOURCE_LABELS[resource]} calendar intensity legend`}>
        {legendStops(Math.round(max), resource).map((stop) => (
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
