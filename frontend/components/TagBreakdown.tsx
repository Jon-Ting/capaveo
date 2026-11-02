"use client";

import { useMemo } from "react";

import { useAggregates, type Granularity } from "../lib/aggregates";
import { useDateRange } from "../lib/dateRange";
import { formatEnergy, formatHours, formatMoney } from "../lib/format";
import { rollupByTag } from "../lib/tagbreakdown";
import { Loading } from "./Loading";
import { QueryError } from "./QueryState";
import { RangeLabel } from "./RangeLabel";

const GRANULARITY: Granularity = "week"; // window totals don't depend on bucketing

export function TagBreakdown() {
  const win = useDateRange();
  const { data: buckets, isLoading, isError, refetch } = useAggregates(
    win.start,
    win.end,
    GRANULARITY,
    true
  );
  const rows = useMemo(() => rollupByTag(buckets ?? []), [buckets]);

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <div className="load-header">
        <h2 style={{ marginTop: 0 }}>Load by tag</h2>
        <RangeLabel />
      </div>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        The full picture: where your time, energy, and money go across every tag. The
        “Who&apos;s draining you” panel below zooms into just the people-category slice of this
        table.
      </p>
      {isLoading ? (
        <Loading />
      ) : isError ? (
        <QueryError message="Couldn't load tag breakdown." onRetry={refetch} />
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
                <td>{formatHours(r.time)}</td>
                <td style={{ color: r.energy < 0 ? "var(--accent)" : "var(--danger)" }}>
                  {formatEnergy(r.energy)}
                </td>
                <td
                  style={{ color: "var(--muted)" }}
                  title="Actual minus estimate, over the events where you logged an actual"
                >
                  {r.energyVariance === null
                    ? "—"
                    : formatEnergy(r.energyVariance, { signed: true })}
                </td>
                <td>{formatMoney(r.money)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
