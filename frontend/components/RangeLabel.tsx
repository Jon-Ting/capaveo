"use client";

import { formatRangeLabel, useDateRange } from "../lib/dateRange";

// Shows which dates the panel covers, e.g. "1 Oct – 31 Dec 2026". Every panel
// reads the same shared window, so they all show the same span; the calendar is
// the single control that moves it.
export function RangeLabel() {
  const { start, end } = useDateRange();
  return (
    <span className="range-label" aria-label={`Showing ${formatRangeLabel(start, end)}`}>
      {formatRangeLabel(start, end)}
    </span>
  );
}
