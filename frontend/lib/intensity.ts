// Relative-within-view color scaling for resource load. No absolute thresholds (V1).

import type { AggregateBucket, ResourceKey } from "./types";

export function amountFor(bucket: AggregateBucket, resource: ResourceKey): number {
  return Number(bucket.totals[resource]);
}

/** Max absolute value across buckets for the chosen resource (the scaling anchor). */
export function maxAbs(buckets: AggregateBucket[], resource: ResourceKey): number {
  return buckets.reduce((m, b) => Math.max(m, Math.abs(amountFor(b, resource))), 0);
}

/**
 * Return the UTC date key used by day-level aggregate buckets.
 *
 * KNOWN LIMITATION (day attribution is by UTC day): events are stored as UTC
 * ISO timestamps (see lib/datetime.ts localInputToIso, which converts local
 * wall-clock -> UTC) and both this key and the backend aggregation
 * (services/aggregation.py bucket_key) bucket by UTC calendar day. The event's
 * stored `tz` is not consulted for attribution. For users far from UTC, a
 * late-night (or early-morning) local event can therefore land on the adjacent
 * UTC calendar day, so its calendar tint and per-day totals may appear one day
 * off from the user's local day. The tint and aggregates stay consistent with
 * each other (both UTC-day), so this is a display attribution limitation, not a
 * calculation bug. Accepted for now; revisiting would require tz-aware
 * bucketing on both frontend and backend.
 */
export function dateKey(date: Date): string {
  return date.toISOString().slice(0, 10);
}

/** Map day aggregate periods to colors using one relative scale for the view. */
export function dayIntensityColors(
  buckets: AggregateBucket[],
  resource: ResourceKey
): Map<string, string> {
  const max = maxAbs(buckets, resource);
  return new Map(
    buckets.map((bucket) => [
      bucket.period,
      intensityColor(amountFor(bucket, resource), max, resource),
    ])
  );
}

/**
 * Color for a value relative to the view's max magnitude.
 * - time/money: sequential blue, light (low) -> dark (high).
 * - energy: diverging, negative=restorative green, positive=draining red.
 * Returns an rgba string; empty/zero -> transparent.
 */
export function intensityColor(
  value: number,
  max: number,
  resource: ResourceKey
): string {
  if (max === 0 || value === 0) return "transparent";
  const ratio = Math.min(Math.abs(value) / max, 1);
  const alpha = 0.15 + ratio * 0.65; // keep text legible

  if (resource === "energy") {
    return value > 0
      ? `rgba(211, 51, 51, ${alpha})` // draining
      : `rgba(45, 160, 90, ${alpha})`; // restorative
  }
  // time / money: sequential blue
  return `rgba(59, 110, 245, ${alpha})`;
}

export type ScalingMode = "relative" | "absolute";

/**
 * Choose the color-scale anchor (the value that maps to full intensity).
 * - relative: the view's own max magnitude (default V1 behavior).
 * - absolute: a fixed anchor — the budget limit when one exists, else fall back
 *   to the relative view max so the calendar still renders sensibly (no error).
 */
export function scalingAnchor(
  buckets: AggregateBucket[],
  resource: ResourceKey,
  mode: ScalingMode,
  budgetLimit: number | null
): number {
  if (mode === "absolute" && budgetLimit != null && budgetLimit > 0) {
    return budgetLimit;
  }
  return maxAbs(buckets, resource);
}

export interface LegendStop {
  label: string;
  color: string;
}

/**
 * The color a legend swatch should paint for a given stop color, so the swatch
 * matches what the grid/chart actually renders. Zero maps to `transparent` in
 * the grid (the card background shows through); the swatch does the same and
 * stays visible via the `.legend-swatch` border. Non-zero stops paint as-is.
 */
export function swatchColor(stopColor: string): string {
  return stopColor;
}

/** Legend entries describing the current scale. */
export function legendStops(max: number, resource: ResourceKey): LegendStop[] {
  if (resource === "energy") {
    return [
      { label: `restorative (−${max})`, color: intensityColor(-max, max, "energy") },
      { label: "neutral", color: "transparent" },
      { label: `draining (+${max})`, color: intensityColor(max, max, "energy") },
    ];
  }
  return [
    { label: "low", color: intensityColor(max * 0.25, max, resource) },
    { label: "high", color: intensityColor(max, max, resource) },
  ];
}
