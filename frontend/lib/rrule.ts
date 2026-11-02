// Compose/parse the subset of RFC 5545 RRULE the event modal exposes:
// FREQ (required), INTERVAL (optional), and an end (never / UNTIL / COUNT).
// The backend stores the rrule as a free string and validates it with
// python-dateutil, so composing the string here is sufficient.

export type Freq = "DAILY" | "WEEKLY" | "MONTHLY" | "YEARLY";

export type RecurrenceEnd =
  | { type: "never" }
  | { type: "until"; date: string } // yyyy-mm-dd (local calendar date)
  | { type: "count"; count: number };

export interface Recurrence {
  freq: Freq;
  interval: number; // >= 1
  end: RecurrenceEnd;
}

const FREQS: readonly Freq[] = ["DAILY", "WEEKLY", "MONTHLY", "YEARLY"];

function isFreq(value: string): value is Freq {
  return (FREQS as readonly string[]).includes(value);
}

// The UNTIL date is treated as a plain calendar date (its yyyy-mm-dd digits are
// preserved verbatim) to avoid timezone drift on round trips. It is emitted at
// end-of-day UTC so the whole chosen day is included in the recurrence.

/** yyyy-mm-dd -> UNTIL value at end-of-day UTC (e.g. 20260630T235959Z). */
function dateToUntil(date: string): string {
  const [y, m, d] = date.split("-");
  return `${y}${m}${d}T235959Z`;
}

/** RFC 5545 UNTIL (e.g. 20260630T235959Z) -> yyyy-mm-dd, preserving the date digits. */
function untilToDate(until: string): string | null {
  const m = until.match(/^(\d{4})(\d{2})(\d{2})(?:T\d{6}Z?)?$/);
  if (!m) return null;
  const [, y, mo, da] = m;
  return `${y}-${mo}-${da}`;
}

/** Build an RRULE string from a structured recurrence, or null for no repeat. */
export function composeRrule(rec: Recurrence | null): string | null {
  if (!rec) return null;
  const parts = [`FREQ=${rec.freq}`];
  if (rec.interval > 1) parts.push(`INTERVAL=${Math.floor(rec.interval)}`);
  if (rec.end.type === "until") parts.push(`UNTIL=${dateToUntil(rec.end.date)}`);
  else if (rec.end.type === "count" && rec.end.count > 0) {
    parts.push(`COUNT=${Math.floor(rec.end.count)}`);
  }
  return parts.join(";");
}

// The only parts the structured editor can represent. A rule carrying anything else
// (BYDAY, BYMONTHDAY, WKST, …) is "custom" and must be kept verbatim, not reduced.
const EDITABLE_PARTS: readonly string[] = ["FREQ", "INTERVAL", "COUNT", "UNTIL"];

/**
 * Parse an RRULE into structured form, or null if not recurring or not representable
 * by the simple editor. A rule with parts outside {FREQ, INTERVAL, COUNT, UNTIL} returns
 * null so the caller keeps the original string rather than silently dropping them.
 */
export function parseRrule(rrule: string | null): Recurrence | null {
  if (!rrule) return null;
  const map = new Map<string, string>();
  for (const part of rrule.split(";")) {
    const [k, v] = part.split("=");
    if (k && v) map.set(k.trim().toUpperCase(), v.trim());
  }
  // A part the editor can't round-trip makes the whole rule custom.
  for (const key of map.keys()) {
    if (!EDITABLE_PARTS.includes(key)) return null;
  }
  const freqRaw = map.get("FREQ");
  if (!freqRaw || !isFreq(freqRaw.toUpperCase())) return null;
  const freq = freqRaw.toUpperCase() as Freq;

  const intervalRaw = map.get("INTERVAL");
  const interval = intervalRaw ? Math.max(1, parseInt(intervalRaw, 10) || 1) : 1;

  let end: RecurrenceEnd = { type: "never" };
  const count = map.get("COUNT");
  const until = map.get("UNTIL");
  if (count) {
    const n = parseInt(count, 10);
    if (n > 0) end = { type: "count", count: n };
  } else if (until) {
    const date = untilToDate(until.toUpperCase());
    if (date) end = { type: "until", date };
  }
  return { freq, interval, end };
}
