import { act, render, renderHook, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { DateRangeProvider, formatRangeLabel, useDateRange } from "../lib/dateRange";

// Build the ISO boundary the app uses for a window edge: the local midnight of a
// given Y/M/D (FullCalendar's currentStart/currentEnd and the picker all produce
// local-midnight instants). Doing it this way keeps the test TZ-agnostic: it
// reproduces exactly how the window is constructed at runtime.
function localMidnightIso(year: number, month0: number, day: number): string {
  return new Date(year, month0, day).toISOString();
}

describe("formatRangeLabel", () => {
  it("shows the inclusive span across months in the same year", () => {
    // Window [1 Oct, 1 Jan) -> covers 1 Oct through 31 Dec 2026.
    const start = localMidnightIso(2026, 9, 1);
    const end = localMidnightIso(2027, 0, 1);
    expect(formatRangeLabel(start, end)).toBe("1 Oct \u2013 31 Dec 2026");
  });

  it("labels a single whole month by its first and last day", () => {
    // [1 Oct, 1 Nov) -> 1 Oct – 31 Oct 2026.
    const start = localMidnightIso(2026, 9, 1);
    const end = localMidnightIso(2026, 10, 1);
    expect(formatRangeLabel(start, end)).toBe("1 Oct \u2013 31 Oct 2026");
  });

  it("includes the start year when the span crosses into a new year", () => {
    // [1 Dec 2026, 1 Feb 2027) -> 1 Dec 2026 – 31 Jan 2027.
    const start = localMidnightIso(2026, 11, 1);
    const end = localMidnightIso(2027, 1, 1);
    expect(formatRangeLabel(start, end)).toBe("1 Dec 2026 \u2013 31 Jan 2027");
  });

  it("handles a window ending just after a leap day", () => {
    // [1 Feb 2028, 1 Mar 2028) in a leap year -> ends on 29 Feb.
    const start = localMidnightIso(2028, 1, 1);
    const end = localMidnightIso(2028, 2, 1);
    expect(formatRangeLabel(start, end)).toBe("1 Feb \u2013 29 Feb 2028");
  });
});

describe("DateRangeProvider", () => {
  it("defaults to the current month so today is always inside the window", () => {
    const { result } = renderHook(() => useDateRange(), {
      wrapper: ({ children }) => <DateRangeProvider>{children}</DateRangeProvider>,
    });
    const now = new Date();
    const start = new Date(result.current.start);
    const end = new Date(result.current.end);
    // Window is the current month: starts on the 1st, ends on the 1st of next month.
    expect(start.getFullYear()).toBe(now.getFullYear());
    expect(start.getMonth()).toBe(now.getMonth());
    expect(start.getDate()).toBe(1);
    expect(end.getMonth()).toBe((now.getMonth() + 1) % 12);
    // Today falls within [start, end).
    expect(now.getTime()).toBeGreaterThanOrEqual(start.getTime());
    expect(now.getTime()).toBeLessThan(end.getTime());
  });

  it("follows setWindow to the calendar's current view period", () => {
    const { result } = renderHook(() => useDateRange(), {
      wrapper: ({ children }) => <DateRangeProvider>{children}</DateRangeProvider>,
    });
    const start = localMidnightIso(2026, 9, 1);
    const end = localMidnightIso(2027, 0, 1);
    act(() => result.current.setWindow(start, end));
    // The hook re-renders with the window the calendar handed it, verbatim.
    expect(result.current.start).toBe(start);
    expect(result.current.end).toBe(end);
  });
});

// A bare consumer that renders the shared range's dates, to prove the label a
// panel shows tracks the window.
function RangeConsumer() {
  const { start, end } = useDateRange();
  return <span data-testid="label">{formatRangeLabel(start, end)}</span>;
}

describe("shared range label", () => {
  it("renders the covered dates for a consumer inside the provider", () => {
    render(
      <DateRangeProvider>
        <RangeConsumer />
      </DateRangeProvider>
    );
    // Default is the current month; the label is a "<d> <Mon> – <d> <Mon> <YYYY>".
    expect(screen.getByTestId("label").textContent).toMatch(
      /^\d+ \w+ \u2013 \d+ \w+ \d{4}$/
    );
  });
});
