// Roll up per-tag totals across all buckets in a windowed aggregate response.

import type { AggregateBucket } from "./types";

export interface TagTotal {
  tag: string;
  time: number;
  energy: number;
  money: number;
}

/** Sum each tag's time/energy/money across every bucket's by_tag breakdown. */
export function rollupByTag(buckets: AggregateBucket[]): TagTotal[] {
  const acc = new Map<string, TagTotal>();
  for (const bucket of buckets) {
    for (const bd of bucket.by_tag ?? []) {
      const cur = acc.get(bd.tag) ?? { tag: bd.tag, time: 0, energy: 0, money: 0 };
      cur.time += Number(bd.totals.time);
      cur.energy += Number(bd.totals.energy);
      cur.money += Number(bd.totals.money);
      acc.set(bd.tag, cur);
    }
  }
  // Sort by absolute energy load (the burnout signal) descending.
  return [...acc.values()].sort((a, b) => Math.abs(b.energy) - Math.abs(a.energy));
}
