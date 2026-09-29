// Human-friendly labels for the ISO period keys the backend emits, so chart
// axes and tooltips read "Feb 9" / "Feb 2026" / "2026" instead of raw keys.
//
// Backend key formats (see backend/app/services/aggregation.py bucket_key):
//   day    -> "YYYY-MM-DD"
//   week   -> "YYYY-MM-DD" (the week's Monday)
//   month  -> "YYYY-MM"
//   year   -> "YYYY"
// Parsing is defensive: an unrecognized key is returned unchanged.

import type { Granularity } from "./aggregates";

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

// Format a "YYYY-MM-DD" key as "Feb 9" without going through Date (which would
// apply a timezone shift and can land on the previous day).
function formatDayKey(period: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(period);
  if (!m) return period;
  const month = Number(m[2]);
  const day = Number(m[3]);
  if (month < 1 || month > 12) return period;
  return `${MONTHS[month - 1]} ${day}`;
}

function formatMonthKey(period: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(period);
  if (!m) return period;
  const month = Number(m[2]);
  if (month < 1 || month > 12) return period;
  return `${MONTHS[month - 1]} ${m[1]}`;
}

/** A short, human-friendly label for a period key at the given granularity. */
export function formatPeriod(period: string, granularity: Granularity): string {
  if (!period) return period;
  switch (granularity) {
    case "day":
      return formatDayKey(period);
    case "week": {
      const label = formatDayKey(period);
      return label === period ? period : `wk of ${label}`;
    }
    case "month":
      return formatMonthKey(period);
    case "year":
      return /^\d{4}$/.test(period) ? period : period;
    default:
      return period;
  }
}
