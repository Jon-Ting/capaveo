// Roll up per-tag totals across all buckets in a windowed aggregate response.

import type { AggregateBucket } from "./types";

export interface TagTotal {
  tag: string;
  time: number;
  energy: number;
  money: number;
  // Logged-actual energy summed across buckets; null when no actual was ever logged
  // for this tag (absent, not zero).
  energyActual: number | null;
  // Σ(actual − estimate) over the occurrences that logged an energy actual; null if none did.
  energyVariance: number | null;
}

// Add a nullable API amount to a running total that stays null until a value arrives.
function addLogged(current: number | null, raw: string | null | undefined): number | null {
  if (raw === null || raw === undefined) return current;
  return (current ?? 0) + Number(raw);
}

/** Sum each tag's time/energy/money (and logged energy actuals) across buckets. */
export function rollupByTag(buckets: AggregateBucket[]): TagTotal[] {
  const acc = new Map<string, TagTotal>();
  for (const bucket of buckets) {
    for (const bd of bucket.by_tag ?? []) {
      const cur =
        acc.get(bd.tag) ??
        { tag: bd.tag, time: 0, energy: 0, money: 0, energyActual: null, energyVariance: null };
      cur.time += Number(bd.totals.time);
      cur.energy += Number(bd.totals.energy);
      cur.money += Number(bd.totals.money);
      cur.energyActual = addLogged(cur.energyActual, bd.actual?.energy);
      // The API's variance already leaves out occurrences without an actual, whose
      // estimates must not count as misses, so sum it rather than actual − estimate.
      cur.energyVariance = addLogged(cur.energyVariance, bd.variance?.energy);
      acc.set(bd.tag, cur);
    }
  }
  // Sort by absolute energy load (the burnout signal) descending.
  return [...acc.values()].sort((a, b) => Math.abs(b.energy) - Math.abs(a.energy));
}
