"use client";

import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { RESOURCE_LABELS, useAggregates, type Granularity } from "../lib/aggregates";
import { amountFor, intensityColor, legendStops, maxAbs } from "../lib/intensity";
import type { ResourceKey } from "../lib/types";

const RESOURCES: ResourceKey[] = ["time", "energy", "money"];
const GRANULARITIES: Granularity[] = ["day", "week", "month", "year"];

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
  const { data: buckets, isLoading } = useAggregates(win.start, win.end, granularity);

  const rows = buckets ?? [];
  const max = useMemo(() => maxAbs(rows, resource), [rows, resource]);

  const chartData = rows.map((b) => ({
    period: b.period,
    value: amountFor(b, resource),
  }));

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
          </div>

          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={chartData} margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
                <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <ReferenceLine y={0} stroke="#999" />
                <Bar dataKey="value">
                  {chartData.map((d) => (
                    <Cell
                      key={d.period}
                      fill={intensityColor(d.value, max, resource) || "#3b6ef5"}
                    />
                  ))}
                </Bar>
              </BarChart>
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
            <span className="legend-note">scaled to this view</span>
          </div>
        </>
      )}
    </div>
  );
}
