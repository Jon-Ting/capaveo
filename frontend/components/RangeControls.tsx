"use client";

import { RANGE_SPANS, useDateRange, type RangeSpan } from "../lib/dateRange";

// Shared prev / today / next + span selector. Any panel can drop this in to let
// the user move the single shared window; every panel reading useDateRange
// updates together.
export function RangeControls() {
  const { span, prev, next, today, setSpan } = useDateRange();
  return (
    <div className="range-controls" role="group" aria-label="Date range">
      <button type="button" onClick={prev} aria-label="Previous range">
        ‹
      </button>
      <button type="button" onClick={today}>
        Today
      </button>
      <button type="button" onClick={next} aria-label="Next range">
        ›
      </button>
      <label className="inline-label">
        Range
        <select
          value={span}
          onChange={(e) => setSpan(Number(e.target.value) as RangeSpan)}
          aria-label="Range span"
        >
          {RANGE_SPANS.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
