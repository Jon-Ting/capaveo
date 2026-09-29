"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

// Preset spans for the shared window, measured in whole months. Panels read a
// single [start, end) window from here so every analytics surface shows the same
// period; prev/next shift the window by its own span so navigation feels natural.
export type RangeSpan = 1 | 3 | 6 | 12;

export const RANGE_SPANS: { label: string; value: RangeSpan }[] = [
  { label: "1 month", value: 1 },
  { label: "3 months", value: 3 },
  { label: "6 months", value: 6 },
  { label: "1 year", value: 12 },
];

export interface DateRange {
  /** ISO start of the window (inclusive). */
  start: string;
  /** ISO end of the window (exclusive). */
  end: string;
  /** Span of the window in whole months. */
  span: RangeSpan;
}

export interface DateRangeContextValue extends DateRange {
  /** Shift the window one span earlier. */
  prev: () => void;
  /** Shift the window one span later. */
  next: () => void;
  /** Jump the window to the span containing today. */
  today: () => void;
  /** Change the span (keeps the current anchor month). */
  setSpan: (span: RangeSpan) => void;
  /** Set the window directly (e.g. driven by the calendar's visible range). */
  setWindow: (start: string, end: string) => void;
}

// Anchor = first day of the window's starting month. The window covers `span`
// whole months from the anchor.
function windowFor(anchor: Date, span: RangeSpan): DateRange {
  const start = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
  const end = new Date(anchor.getFullYear(), anchor.getMonth() + span, 1);
  return { start: start.toISOString(), end: end.toISOString(), span };
}

const DEFAULT_SPAN: RangeSpan = 3;

function defaultAnchor(): Date {
  const now = new Date();
  // Start one month back so the near past is visible alongside the forecast.
  return new Date(now.getFullYear(), now.getMonth() - 1, 1);
}

const DateRangeContext = createContext<DateRangeContextValue | null>(null);

export function DateRangeProvider({ children }: { children: ReactNode }) {
  const [anchor, setAnchor] = useState<Date>(defaultAnchor);
  const [span, setSpanState] = useState<RangeSpan>(DEFAULT_SPAN);

  const prev = useCallback(
    () => setAnchor((a) => new Date(a.getFullYear(), a.getMonth() - span, 1)),
    [span]
  );
  const next = useCallback(
    () => setAnchor((a) => new Date(a.getFullYear(), a.getMonth() + span, 1)),
    [span]
  );
  const today = useCallback(() => setAnchor(defaultAnchor()), []);
  const setSpan = useCallback((s: RangeSpan) => setSpanState(s), []);
  const setWindow = useCallback((start: string, _end: string) => {
    const d = new Date(start);
    setAnchor(new Date(d.getFullYear(), d.getMonth(), 1));
  }, []);

  const value = useMemo<DateRangeContextValue>(() => {
    const win = windowFor(anchor, span);
    return { ...win, prev, next, today, setSpan, setWindow };
  }, [anchor, span, prev, next, today, setSpan, setWindow]);

  return <DateRangeContext.Provider value={value}>{children}</DateRangeContext.Provider>;
}

// Fallback used when a panel is rendered outside a provider (e.g. in isolation
// tests). It yields a stable default window with no-op navigation so panels keep
// working standalone.
function fallbackValue(): DateRangeContextValue {
  const win = windowFor(defaultAnchor(), DEFAULT_SPAN);
  const noop = () => {};
  return { ...win, prev: noop, next: noop, today: noop, setSpan: noop, setWindow: noop };
}

export function useDateRange(): DateRangeContextValue {
  return useContext(DateRangeContext) ?? fallbackValue();
}
