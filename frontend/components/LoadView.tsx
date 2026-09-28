"use client";

import { useMemo, useState } from "react";
import {
  Bar,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { RESOURCE_LABELS, useAggregates, type Granularity } from "../lib/aggregates";
import { useBudgets } from "../lib/budgets";
import {
  amountFor,
  intensityColor,
  legendStops,
  scalingAnchor,
  type ScalingMode,
} from "../lib/intensity";
import type { AggregateBucket, ResourceKey } from "../lib/types";

const RESOURCES: ResourceKey[] = ["time", "energy", "money"];
const GRANULARITIES: Granularity[] = ["day", "week", "month", "year"];
// Rolling window is expressed in trailing buckets at the current granularity.
const ROLLING_OPTIONS = [
  { label: "off", value: 0 },
  { label: "3", value: 3 },
  { label: "7", value: 7 },
];

function defaultWindow() {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const end = new Date(now.getFullYear(), now.getMonth() + 3, 1);
  return { start: start.toISOString(), end: end.toISOString() };
}

export function LoadView() {
  const [win] = useState(defaultWindow);
  const [resource, setResource] = useState<ResourceKey>("energy");
  const [granularity, setGranularity] = useState<Granularity>("week");
  const [rollingWindow, setRollingWindow] = useState(0);
  const [scaleMode, setScaleMode] = useState<ScalingMode>("relative");
  const { data: buckets, isLoading } = useAggregates(
    win.start,
    win.end,
    granularity,
    false,
    rollingWindow > 0 ? rollingWindow : null,
    true // include breach flags
  );
  const { data: budgets } = useBudgets();

  // The global (untagged) budget for the current resource + granularity, if any.
  const activeBudget = (budgets ?? []).find(
    (b) => b.resource_key === resource && b.granularity === granularity && b.tag_id === null
  );
  const budgetLimit = activeBudget ? Number(activeBudget.limit_amount) : null;

  const rows = buckets ?? [];
  // In absolute mode the color scale is anchored to the budget limit (falls back to
  // the relative view max when no budget exists), so colors mean the same across views.
  const max = useMemo(
    () => scalingAnchor(rows, resource, scaleMode, budgetLimit),
    [rows, resource, scaleMode, budgetLimit]
  );

  // Time is derived from duration and has no separate actual to compare against.
  const hasActual = resource !== "time";
  const actualFor = (b: (typeof rows)[number]): number | null => {
    if (!hasActual) return null;
    const raw = b.actual?.[resource as "energy" | "money"];
    return raw === null || raw === undefined ? null : Number(raw);
  };

  const rollingFor = (b: AggregateBucket): number | null => {
    const raw = b.rolling?.[resource];
    return raw === null || raw === undefined ? null : Number(raw);
  };

  // Breached if any budget (global or tag-scoped) is exceeded for this resource.
  const isBreached = (b: AggregateBucket): boolean =>
    (b.breaches ?? []).some((m) => m.resource_key === resource);

  const chartData = rows.map((b) => ({
    period: b.period,
    value: amountFor(b, resource),
    actual: actualFor(b),
    rolling: rollingFor(b),
    breached: isBreached(b),
  }));
  const breachCount = chartData.filter((d) => d.breached).length;
  const anyBreaches = breachCount > 0;
  const anyActuals = chartData.some((d) => d.actual !== null);
  const showRolling = rollingWindow > 0 && chartData.some((d) => d.rolling !== null);

  const total = chartData.reduce((s, r) => s + r.value, 0);
  const peak = chartData.reduce(
    (best, r) => (Math.abs(r.value) > Math.abs(best.value) ? r : best),
    { period: "—", value: 0 }
  );

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <div className="load-header">
        <h2 style={{ margin: 0 }}>Resource load</h2>
        <div className="load-controls">
          <label className="inline-label">
            Resource
            <select
              value={resource}
              onChange={(e) => setResource(e.target.value as ResourceKey)}
            >
              {RESOURCES.map((r) => (
                <option key={r} value={r}>
                  {RESOURCE_LABELS[r]}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            Per
            <select
              value={granularity}
              onChange={(e) => setGranularity(e.target.value as Granularity)}
            >
              {GRANULARITIES.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            Rolling
            <select
              value={rollingWindow}
              onChange={(e) => setRollingWindow(Number(e.target.value))}
            >
              {ROLLING_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            Scale
            <select
              value={scaleMode}
              onChange={(e) => setScaleMode(e.target.value as ScalingMode)}
            >
              <option value="relative">relative</option>
              <option value="absolute">absolute</option>
            </select>
          </label>
        </div>
      </div>

      {isLoading ? (
        <p>Loading load…</p>
      ) : rows.length === 0 ? (
        <p style={{ color: "var(--muted)" }}>No events in this window yet.</p>
      ) : (
        <>
          <div className="totals-row">
            <div>
              <div className="totals-num">{total.toFixed(1)}</div>
              <div className="totals-label">total {resource}</div>
            </div>
            <div>
              <div className="totals-num">{peak.value.toFixed(1)}</div>
              <div className="totals-label">heaviest {granularity} ({peak.period})</div>
            </div>
            {(budgetLimit != null || anyBreaches) && (
              <div>
                <div className="totals-num" style={{ color: breachCount ? "var(--danger)" : undefined }}>
                  {breachCount}
                </div>
                <div className="totals-label">{granularity}s over budget</div>
              </div>
            )}
          </div>

          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <ComposedChart data={chartData} margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
                <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                {(anyActuals || showRolling) && <Legend />}
                <ReferenceLine y={0} stroke="#999" />
                {budgetLimit != null && (
                  <ReferenceLine
                    y={budgetLimit}
                    stroke="#d33333"
                    strokeDasharray="4 3"
                    label={{ value: `budget ${budgetLimit}`, position: "right", fontSize: 10 }}
                  />
                )}
                <Bar dataKey="value" name="estimated">
                  {chartData.map((d) => (
                    <Cell
                      key={d.period}
                      fill={intensityColor(d.value, max, resource) || "#3b6ef5"}
                      stroke={d.breached ? "#d33333" : undefined}
                      strokeWidth={d.breached ? 2 : undefined}
                    />
                  ))}
                </Bar>
                {anyActuals && (
                  <Bar dataKey="actual" name="actual" fill="#666" fillOpacity={0.55} />
                )}
                {showRolling && (
                  <Line
                    type="monotone"
                    dataKey="rolling"
                    name={`rolling (${rollingWindow})`}
                    stroke="#111"
                    strokeWidth={2}
                    dot={false}
                  />
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>

          <div className="legend">
            {legendStops(Math.round(max), resource).map((s) => (
              <span key={s.label} className="legend-item">
                <span
                  className="legend-swatch"
                  style={{ background: s.color === "transparent" ? "#eee" : s.color }}
                />
                {s.label}
              </span>
            ))}
            <span className="legend-note">
              {scaleMode === "absolute" && budgetLimit != null
                ? `scaled to budget (${budgetLimit})`
                : scaleMode === "absolute"
                  ? "absolute (no budget set — using view max)"
                  : "scaled to this view"}
            </span>
          </div>
        </>
      )}
    </div>
  );
}
