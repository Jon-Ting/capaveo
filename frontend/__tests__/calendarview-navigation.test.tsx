import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Capture the [start, end) window each data hook is called with, so we can assert
// the fetch range tracks the calendar's whole visible range (not just its start).
interface Call {
  start: string;
  end: string;
}
let occurrenceCalls: Call[] = [];
let aggregateCalls: Call[] = [];
// Flip to true to simulate the first load (before any data has arrived).
let loading = false;

vi.mock("../lib/events", () => ({
  useOccurrences: (start: string, end: string) => {
    occurrenceCalls.push({ start, end });
    return { data: loading ? undefined : [], isLoading: loading, isFetching: loading };
  },
}));

vi.mock("../lib/aggregates", () => ({
  useAggregates: (start: string, end: string) => {
    aggregateCalls.push({ start, end });
    return { data: [] };
  },
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

vi.mock("../components/EventModal", () => ({ EventModal: () => null }));

import { CalendarView } from "../components/CalendarView";
import { DateRangeProvider, formatRangeLabel, useDateRange } from "../lib/dateRange";

function latest(calls: Call[]): Call {
  return calls[calls.length - 1];
}

// Surfaces the shared analytics range so a test can assert the calendar anchors
// it on the view's current period, not the padded grid's first cell.
function SharedRangeProbe() {
  const { start, end } = useDateRange();
  return (
    <>
      <span data-testid="shared-start">{start}</span>
      <span data-testid="shared-label">{formatRangeLabel(start, end)}</span>
    </>
  );
}

// Whole months between two ISO instants, i.e. the span the fetch window covers.
function monthSpan(call: Call): number {
  const s = new Date(call.start);
  const e = new Date(call.end);
  return (e.getFullYear() - s.getFullYear()) * 12 + (e.getMonth() - s.getMonth());
}

describe("CalendarView fetch window", () => {
  beforeEach(() => {
    occurrenceCalls = [];
    aggregateCalls = [];
    loading = false;
  });

  it("fetches a window that wraps the whole visible year, not just its start month", async () => {
    render(<CalendarView />);

    // Switch to the year view; its visible range spans ~12 months.
    fireEvent.click(screen.getByRole("button", { name: "year" }));

    await waitFor(() =>
      expect(document.querySelector(".fc-multiMonthYear-view")).not.toBeNull()
    );

    // The latest fetch window must cover the whole year plus padding, so the
    // back half of the year (Oct–Dec) is included rather than cut off at ~Apr.
    const win = latest(occurrenceCalls);
    expect(monthSpan(win)).toBeGreaterThanOrEqual(12);
    // Aggregates (day tints) use the same window.
    expect(latest(aggregateCalls).start).toBe(win.start);
    expect(latest(aggregateCalls).end).toBe(win.end);
  });

  it("covers the visible range on both sides of its start", async () => {
    render(<CalendarView />);

    fireEvent.click(screen.getByRole("button", { name: "year" }));
    await waitFor(() =>
      expect(document.querySelector(".fc-multiMonthYear-view")).not.toBeNull()
    );

    const win = latest(occurrenceCalls);
    // A multi-month view's visible range starts around new year; the window must
    // extend well past it (into Q4), which the old start-anchored window did not.
    const start = new Date(win.start);
    const end = new Date(win.end);
    expect(end.getTime() - start.getTime()).toBeGreaterThan(300 * 24 * 60 * 60 * 1000);
  });
});

describe("CalendarView stays mounted", () => {
  beforeEach(() => {
    occurrenceCalls = [];
    aggregateCalls = [];
    loading = false;
  });

  it("does not unmount the calendar grid when navigating (data kept via placeholder)", async () => {
    const { container } = render(<CalendarView />);
    expect(container.querySelector(".fc")).not.toBeNull();

    // Paging forward keeps the grid mounted; with keepPreviousData, isLoading
    // stays false so the grid is never replaced by a full-screen spinner.
    const nextBtn = container.querySelector<HTMLButtonElement>(".fc-next-button")!;
    fireEvent.click(nextBtn);
    fireEvent.click(nextBtn);

    await waitFor(() => expect(container.querySelector(".fc")).not.toBeNull());
    // No blocking spinner took the grid's place.
    expect(container.querySelector(".fc")).not.toBeNull();
  });

  it("shows a blocking spinner only before the first data arrives", () => {
    loading = true;
    const { container } = render(<CalendarView />);
    // On first load the grid can be absent while the spinner shows.
    expect(screen.getByText(/loading/i)).toBeInTheDocument();
  });
});

describe("CalendarView drives the shared analytics range", () => {
  beforeEach(() => {
    occurrenceCalls = [];
    aggregateCalls = [];
    loading = false;
  });

  it("anchors the shared range on the view's current month, not the padded grid", async () => {
    render(
      <DateRangeProvider>
        <CalendarView />
        <SharedRangeProbe />
      </DateRangeProvider>
    );

    // The month view opens on today's month. The shared range must be the month
    // itself (starting on the 1st), not the grid's first cell — which in month
    // view is usually a day in the previous month.
    const sharedStart = new Date(
      screen.getByTestId("shared-start").textContent!
    );
    const now = new Date();
    expect(sharedStart.getFullYear()).toBe(now.getFullYear());
    expect(sharedStart.getMonth()).toBe(now.getMonth());
    expect(sharedStart.getDate()).toBe(1);

    // And it covers today, whatever the view length (the "Today" requirement).
    const label = screen.getByTestId("shared-label").textContent!;
    expect(label).toMatch(/^1 \w+ \u2013 \d+ \w+ \d{4}$/);
  });
});
