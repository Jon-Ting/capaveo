import { act, render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Capture the FullCalendar props so a test can invoke the `select` callback with
// a SelectArg, exercising CalendarView's selection→form wiring without relying on
// jsdom pointer geometry (which FullCalendar's interaction plugin needs).
let fcProps: Record<string, unknown> | null = null;
vi.mock("@fullcalendar/react", () => ({
  default: (props: Record<string, unknown>) => {
    fcProps = props;
    return null;
  },
}));
// The plugins are only passed through; stub them so the mocked component mounts.
vi.mock("@fullcalendar/daygrid", () => ({ default: {} }));
vi.mock("@fullcalendar/timegrid", () => ({ default: {} }));
vi.mock("@fullcalendar/multimonth", () => ({ default: {} }));
vi.mock("@fullcalendar/interaction", () => ({ default: {} }));

vi.mock("../lib/events", () => ({
  useOccurrences: () => ({ data: [], isLoading: false, isFetching: false }),
}));
vi.mock("../lib/aggregates", () => ({
  useAggregates: () => ({ data: [] }),
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

// Record the props the modal opens with, so the selection's range is observable.
let modalProps: Record<string, unknown> | null = null;
vi.mock("../components/EventModal", () => ({
  EventModal: (props: Record<string, unknown>) => {
    modalProps = props;
    return null;
  },
}));

import { CalendarView } from "../components/CalendarView";

// Minimal stand-in for FullCalendar's SelectArg.
function selectArg(start: Date, end: Date, allDay: boolean) {
  return { start, end, allDay, startStr: start.toISOString(), endStr: end.toISOString() };
}

describe("CalendarView create-from-selection", () => {
  beforeEach(() => {
    fcProps = null;
    modalProps = null;
  });

  it("wires selectable with a select handler (the bug: selectable with no handler)", () => {
    render(<CalendarView />);
    expect(fcProps!.selectable).toBe(true);
    expect(typeof fcProps!.select).toBe("function");
  });

  it("opens the form as all-day for a month-view day click (allDay selection)", async () => {
    render(<CalendarView />);
    const start = new Date("2026-11-04T00:00:00");
    // FullCalendar's all-day selection end is exclusive: a one-day click → next day.
    const end = new Date("2026-11-05T00:00:00");
    act(() => (fcProps!.select as (a: unknown) => void)(selectArg(start, end, true)));

    await waitFor(() => expect(modalProps).not.toBeNull());
    expect(modalProps!.eventId).toBeNull();
    expect(modalProps!.initialAllDay).toBe(true);
    expect(modalProps!.initialStart).toBe(start.toISOString());
    expect(modalProps!.initialEnd).toBe(end.toISOString());
  });

  it("opens the form with the dragged range for a timed (week/day) selection", async () => {
    render(<CalendarView />);
    const start = new Date("2026-11-04T13:00:00");
    const end = new Date("2026-11-04T15:30:00");
    act(() => (fcProps!.select as (a: unknown) => void)(selectArg(start, end, false)));

    await waitFor(() => expect(modalProps).not.toBeNull());
    expect(modalProps!.initialAllDay).toBe(false);
    expect(modalProps!.initialStart).toBe(start.toISOString());
    expect(modalProps!.initialEnd).toBe(end.toISOString());
  });
});
