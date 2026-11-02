import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// Mutable mock state so individual tests can vary the events/aggregate mocks.
let mockOccurrences: unknown[] = [];
let mockBuckets: unknown[] = [];

vi.mock("../lib/events", () => ({
  useOccurrences: () => ({ data: mockOccurrences, isLoading: false }),
}));

vi.mock("../lib/aggregates", () => ({
  useAggregates: () => ({ data: mockBuckets }),
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

// Isolate CalendarView from the modal (and its data hooks); it never opens here.
vi.mock("../components/EventModal", () => ({
  EventModal: () => null,
}));

import { CalendarView } from "../components/CalendarView";
import { localDateKey } from "../lib/datetime";

// Build day keys in the currently-visible month so the cells are rendered by the
// default dayGridMonth view (which opens on today's month).
const now = new Date();
const pad = (n: number) => String(n).padStart(2, "0");
const dayKey = (day: number) =>
  `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(day)}`;
const DRAINING = dayKey(10);
const RESTORATIVE = dayKey(20);

function tint(container: HTMLElement, date: string): HTMLElement | null {
  return container.querySelector(`.day-intensity[data-date="${date}"]`);
}

// FullCalendar stamps each day cell with the cell's own date.
function cell(container: HTMLElement, date: string): HTMLElement | null {
  return container.querySelector(`td.fc-daygrid-day[data-date="${date}"]`);
}

describe("CalendarView intensity coloring", () => {
  beforeEach(() => {
    mockOccurrences = [];
    mockBuckets = [];
  });

  it("recolors already-mounted day cells when the resource changes (no navigation)", async () => {
    mockBuckets = [
      { period: DRAINING, totals: { time: "2", energy: "8", money: "30" }, by_tag: null },
      { period: RESTORATIVE, totals: { time: "1", energy: "-4", money: "50" }, by_tag: null },
    ];

    const { container } = render(<CalendarView />);

    // Default resource is energy: a positive-energy day is painted "draining" red.
    await waitFor(() => expect(tint(container, DRAINING)).not.toBeNull());
    expect(tint(container, DRAINING)!.style.backgroundColor).toContain("211, 51, 51");
    // A negative-energy day is painted "restorative" green.
    expect(tint(container, RESTORATIVE)!.style.backgroundColor).toContain("45, 160, 90");

    // Switch "Color by" to money without navigating the calendar.
    fireEvent.change(container.querySelector("select")!, { target: { value: "money" } });

    // The same, already-mounted cell repaints with the money (blue) scale.
    await waitFor(() =>
      expect(tint(container, DRAINING)!.style.backgroundColor).toContain("59, 110, 245")
    );
    expect(tint(container, RESTORATIVE)!.style.backgroundColor).toContain("59, 110, 245");
  });

  it("paints colors once aggregates arrive even if buckets start empty", async () => {
    // First render with no aggregate data (e.g. still loading independently).
    const { container, rerender } = render(<CalendarView />);
    expect(tint(container, DRAINING)).toBeNull();

    // Aggregates resolve; a re-render must repaint mounted cells (no navigation).
    mockBuckets = [
      { period: DRAINING, totals: { time: "2", energy: "8", money: "0" }, by_tag: null },
    ];
    rerender(<CalendarView />);

    await waitFor(() => expect(tint(container, DRAINING)).not.toBeNull());
    expect(tint(container, DRAINING)!.style.backgroundColor).toContain("211, 51, 51");
  });

  it("labels each day with its load value (non-color cue) for the active resource", async () => {
    mockBuckets = [
      { period: DRAINING, totals: { time: "2", energy: "8", money: "30" }, by_tag: null },
    ];

    const { container } = render(<CalendarView />);

    // The day number carries an aria-label with the numeric energy load, so the
    // intensity is perceivable without the color tint.
    await waitFor(() => {
      const cell = container.querySelector(
        `.day-number[aria-label*="load 8.0"]`
      );
      expect(cell).not.toBeNull();
    });
  });

  it("shows a day's load and budget marker on that day's own cell", async () => {
    // East of UTC (TZ=Australia/Sydney), keying cells by their UTC date put each
    // day's load on the next day's cell.
    mockBuckets = [
      {
        period: DRAINING,
        totals: { time: "2", energy: "8", money: "0" },
        by_tag: null,
        breaches: [
          {
            period: DRAINING,
            resource_key: "energy",
            tag: null,
            limit: "3",
            actual: "8",
            overage: "5",
          },
        ],
      },
    ];

    const { container } = render(<CalendarView />);

    await waitFor(() =>
      expect(cell(container, DRAINING)?.querySelector(".day-intensity")).not.toBeNull()
    );
    const own = cell(container, DRAINING)!;
    expect(own.querySelector('.day-number[aria-label*="load 8.0"]')).not.toBeNull();
    expect(own.querySelector(".day-breach")).not.toBeNull();
    for (const neighbour of [dayKey(9), dayKey(11)]) {
      expect(cell(container, neighbour)?.querySelector(".day-intensity")).toBeNull();
    }
  });

  it("renders the tint as a cell-filling overlay inside the day frame", async () => {
    // The tint fills the whole day cell, not the ~24x26px day-number box. The
    // overlay uses inset:0, and globals.css neutralises the day-number anchor as
    // a containing block (position:static) so that inset resolves against
    // .fc-daygrid-day-frame. Guard both: the overlay element and the CSS rule the
    // fix depends on (jsdom does no layout, so the rule presence is the guard
    // against a silent revert to the tiny-box behaviour).
    mockBuckets = [
      { period: DRAINING, totals: { time: "2", energy: "8", money: "0" }, by_tag: null },
    ];

    const { container } = render(<CalendarView />);

    const el = await waitFor(() => {
      const t = tint(container, DRAINING);
      expect(t).not.toBeNull();
      return t as HTMLElement;
    });
    // The overlay lives inside the day cell's frame (what we want it to fill),
    // reached via the day-number anchor that FullCalendar nests content in.
    expect(el.closest(".fc-daygrid-day-frame")).not.toBeNull();

    const css = readFileSync(
      resolve(__dirname, "../app/globals.css"),
      "utf8"
    );
    // The day-number anchor must not be the overlay's containing block.
    expect(css).toMatch(
      /\.fc-daygrid-day-top\s+\.fc-daygrid-day-number\s*\{[^}]*position:\s*static/
    );
    // The overlay fills its containing block.
    expect(css).toMatch(/\.day-intensity\s*\{[^}]*inset:\s*0/);
  });

  it("marks an over-budget day with a text reason, not color alone", async () => {
    mockBuckets = [
      {
        period: DRAINING,
        totals: { time: "2", energy: "8", money: "0" },
        by_tag: null,
        breaches: [
          {
            period: DRAINING,
            resource_key: "energy",
            tag: "Family",
            limit: "3",
            actual: "8",
            overage: "5",
          },
        ],
      },
    ];

    const { container, findByText } = render(<CalendarView />);

    // Breach reason is exposed as DOM text (screen-reader accessible), not only a
    // hover title, and the cell carries a non-color breach modifier.
    expect(await findByText(/over budget: family/i)).toBeInTheDocument();
    await waitFor(() =>
      expect(tint(container, DRAINING)?.classList.contains("day-intensity--breach")).toBe(true)
    );
  });
});

describe("CalendarView all-day events", () => {
  beforeEach(() => {
    mockOccurrences = [];
    mockBuckets = [];
  });

  it("renders an all-day occurrence as an all-day event (no time shown)", async () => {
    mockOccurrences = [
      {
        event_id: "ad1",
        title: "Leave",
        // Local midnight of the 10th; FullCalendar renders it on the day row.
        start_at: new Date(`${DRAINING}T00:00:00`).toISOString(),
        end_at: new Date(`${dayKey(11)}T00:00:00`).toISOString(),
        all_day: true,
        duration_hours: 24,
        is_recurring: false,
        costs: [],
        tags: [],
      },
    ];

    const { container } = render(<CalendarView />);

    const event = await waitFor(() => {
      const el = screen.getByText("Leave").closest(".fc-event");
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    // All-day daygrid events carry no time prefix, unlike timed ones.
    expect(event.querySelector(".fc-event-time")).toBeNull();
  });
});

// The local Monday of the week containing `date`: the backend's week key
// (services/aggregation.py bucket_key).
function mondayOf(date: Date): string {
  const daysSinceMonday = (date.getDay() + 6) % 7;
  return localDateKey(
    new Date(date.getFullYear(), date.getMonth(), date.getDate() - daysSinceMonday)
  );
}

// Weekly totals and budgets run Monday to Sunday, so the calendar's weeks must
// too. FullCalendar's default (en-US) week starts on Sunday.
describe("CalendarView week start", () => {
  beforeEach(() => {
    mockOccurrences = [];
    mockBuckets = [];
  });

  it("starts every month-view row on Monday", () => {
    const { container } = render(<CalendarView />);

    const headers = container.querySelectorAll("th.fc-col-header-cell");
    expect(headers).toHaveLength(7);
    expect(headers[0]).toHaveClass("fc-day-mon");
    expect(headers[6]).toHaveClass("fc-day-sun");

    // Each week row is the parent of its seven day cells.
    const rows = new Set(
      Array.from(container.querySelectorAll("td.fc-daygrid-day"), (td) => td.parentElement!)
    );
    expect(rows.size).toBeGreaterThanOrEqual(4);
    for (const row of rows) {
      const days = row.querySelectorAll("td.fc-daygrid-day");
      expect(days).toHaveLength(7);
      expect(days[0]).toHaveClass("fc-day-mon");
      expect(days[6]).toHaveClass("fc-day-sun");
    }
  });

  it("shows the same Monday-to-Sunday week as the backend in week view", async () => {
    const { container } = render(<CalendarView />);

    fireEvent.click(screen.getByRole("button", { name: "week" }));

    await waitFor(() =>
      expect(container.querySelector(".fc-timeGridWeek-view")).not.toBeNull()
    );
    const days = Array.from(
      container.querySelectorAll("th.fc-col-header-cell"),
      (th) => th.getAttribute("data-date")
    );
    expect(days).toHaveLength(7);
    expect(days[0]).toBe(mondayOf(new Date()));
  });
});
