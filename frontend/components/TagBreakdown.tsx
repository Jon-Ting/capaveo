"use client";

import { useMemo, useState } from "react";

import { useAggregates, type Granularity } from "../lib/aggregates";
import { rollupByTag } from "../lib/tagbreakdown";

function defaultWindow() {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const end = new Date(now.getFullYear(), now.getMonth() + 3, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

const GRANULARITY: Granularity = "week"; // window totals don't depend on bucketing

export function TagBreakdown() {
  const [win] = useState(defaultWindow);
  const { data: buckets, isLoading } = useAggregates(win.start, win.end, GRANULARITY, true);
  const rows = useMemo(() => rollupByTag(buckets ?? []), [buckets]);

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Load by tag</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        Where your time, energy, and money go — tag people-categories to see their toll.
      </p>
      {isLoading ? (
        <p>Loading…</p>
      ) : rows.length === 0 ? (
        <p style={{ color: "var(--muted)" }}>No tagged events in this window yet.</p>
      ) : (
        <table className="breakdown">
          <thead>
            <tr>
              <th>Tag</th>
              <th>Time (h)</th>
              <th>Energy</th>
              <th>Energy variance</th>
              <th>Money</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.tag}>
                <td>{r.tag}</td>
                <td>{r.time.toFixed(1)}</td>
                <td style={{ color: r.energy < 0 ? "var(--accent)" : "var(--danger)" }}>
                  {r.energy.toFixed(1)}
                </td>
                <td
                  style={{ color: "var(--muted)" }}
                  title="Logged actual minus estimated; blank until you log actuals"
                >
                  {r.energyVariance === null
                    ? "—"
                    : `${r.energyVariance > 0 ? "+" : ""}${r.energyVariance.toFixed(1)}`}
                </td>
                <td>{r.money.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
