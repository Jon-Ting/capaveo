// Helpers to bridge <input type="datetime-local"> (local, no tz) and ISO UTC.

/** ISO string -> value for a datetime-local input (local wall time, minute precision). */
export function isoToLocalInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

/**
 * datetime-local value -> ISO UTC string.
 *
 * The wall-clock time the user typed is read in the browser's zone, which the
 * event form also sends as the event's `tz`. The backend groups days, weeks and
 * months in the user's zone (services/aggregation.py bucket_key).
 */
export function localInputToIso(local: string): string {
  return new Date(local).toISOString();
}

/** Local calendar date of `date` as "YYYY-MM-DD" (also an <input type="date"> value). */
export function localDateKey(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** Find the estimated amount for a resource in a cost list, or "" if absent. */
export function costAmount(
  costs: { resource_key: string; estimated_amount: string }[],
  key: string
): string {
  const c = costs.find((x) => x.resource_key === key);
  return c ? c.estimated_amount : "";
}

/** Find the actual amount for a resource, or "" if unset/absent. */
export function actualAmount(
  costs: { resource_key: string; actual_amount: string | null }[],
  key: string
): string {
  const c = costs.find((x) => x.resource_key === key);
  return c && c.actual_amount != null ? c.actual_amount : "";
}
