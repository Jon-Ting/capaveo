"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

// The single shared window every analytics panel reads, so all surfaces show the
// same period. The calendar is the one control that moves it: its current view
// period (FullCalendar's view.currentStart / currentEnd — the month/week/day the
// user is looking at, not the padded grid) drives this window via setWindow. The
// panels just display the window and its dates; they don't move it themselves.

export interface DateRange {
  /** ISO start of the window (inclusive). */
  start: string;
  /** ISO end of the window (exclusive). */
  end: string;
}

export interface DateRangeContextValue extends DateRange {
  /**
   * Set the window directly from the calendar's current view period. Takes the
   * [currentStart, currentEnd) of the visible view (not the padded grid), so the
   * panels report on exactly the period shown in the calendar.
   */
  setWindow: (start: string, end: string) => void;
}

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

// Default window: the current month, so "today" is always inside it whatever the
// view length. The calendar overwrites this on its first datesSet.
function defaultWindow(): DateRange {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), 1);
  const end = new Date(now.getFullYear(), now.getMonth() + 1, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

/**
 * A human-readable label for a [start, end) window's inclusive date span, e.g.
 * "1 Oct – 31 Dec 2026". `end` is exclusive, so the last day shown is end − 1 day.
 * The year is only repeated on the start date when the two ends differ in year.
 */
export function formatRangeLabel(startISO: string, endISO: string): string {
  const start = new Date(startISO);
  // The window end is exclusive; the last covered day is the day before it.
  const lastDay = new Date(new Date(endISO).getTime() - 24 * 60 * 60 * 1000);
  const sameYear = start.getFullYear() === lastDay.getFullYear();
  const startLabel = sameYear
    ? `${start.getDate()} ${MONTHS[start.getMonth()]}`
    : `${start.getDate()} ${MONTHS[start.getMonth()]} ${start.getFullYear()}`;
  const endLabel = `${lastDay.getDate()} ${MONTHS[lastDay.getMonth()]} ${lastDay.getFullYear()}`;
  return `${startLabel} \u2013 ${endLabel}`;
}

const DateRangeContext = createContext<DateRangeContextValue | null>(null);

export function DateRangeProvider({ children }: { children: ReactNode }) {
  const [win, setWin] = useState<DateRange>(defaultWindow);

  const setWindow = useCallback((start: string, end: string) => {
    setWin({ start, end });
  }, []);

  const value = useMemo<DateRangeContextValue>(
    () => ({ ...win, setWindow }),
    [win, setWindow]
  );

  return <DateRangeContext.Provider value={value}>{children}</DateRangeContext.Provider>;
}

// Fallback used when a panel is rendered outside a provider (e.g. in isolation
// tests). It yields a stable default window with a no-op setter so panels keep
// working standalone.
function fallbackValue(): DateRangeContextValue {
  return { ...defaultWindow(), setWindow: () => {} };
}

export function useDateRange(): DateRangeContextValue {
  return useContext(DateRangeContext) ?? fallbackValue();
}
