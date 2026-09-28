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

import { usePeopleLoad } from "../lib/peopleLoad";

// Horizon options in days, forward from today (this is a forecast, not a review).
const HORIZONS = [
  { label: "30 days", value: 30 },
  { label: "90 days", value: 90 },
  { label: "1 year", value: 365 },
];

function windowFrom(days: number) {
  const start = new Date();
  const end = new Date(start.getTime() + days * 24 * 60 * 60 * 1000);
  return { start: start.toISOString(), end: end.toISOString() };
}

export function PeopleLoadPanel() {
  const [days, setDays] = useState(90);
  const win = useMemo(() => windowFrom(days), [days]);
  const { data, isLoading } = usePeopleLoad(win.start, win.end);

  const rows = data?.rows ?? [];
  const chart = useMemo(
    () => rows.map((r) => ({ tag: r.tag, value: Number(r.energy), color: r.color })),
    [rows]
  );

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <h2 style={{ marginTop: 0 }}>Who&apos;s draining you</h2>
        <label style={{ fontSize: 13, color: "var(--muted)" }}>
          Next{" "}
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {HORIZONS.map((h) => (
              <option key={h.value} value={h.value}>
                {h.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p style={{ color: "var(--muted)", marginTop: "-0.25rem" }}>
        People-category tags ranked by the energy they&apos;ll cost. Negative means restorative.
      </p>

      {isLoading ? (
        <p>Loading…</p>
      ) : rows.length === 0 ? (
        <p style={{ color: "var(--muted)" }}>
          No people-category load in this window. Tag events with a “people”-kind tag to see which
          categories cost you the most.
        </p>
      ) : (
        <>
          <div style={{ width: "100%", height: Math.max(160, rows.length * 44) }}>
            <ResponsiveContainer>
              <BarChart
                data={chart}
                layout="vertical"
                margin={{ top: 8, right: 16, bottom: 8, left: 40 }}
              >
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="tag" tick={{ fontSize: 11 }} width={90} />
                <Tooltip />
                <ReferenceLine x={0} stroke="#999" />
                <Bar dataKey="value" name="energy">
                  {chart.map((d) => (
                    <Cell key={d.tag} fill={d.value < 0 ? "#2da05a" : d.color || "#d33333"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <table className="breakdown">
            <thead>
              <tr>
                <th>Category</th>
                <th>Energy</th>
                <th>Time (h)</th>
                <th>Money</th>
                <th>Events</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const energy = Number(r.energy);
                return (
                  <tr key={r.tag}>
                    <td>{r.tag}</td>
                    <td style={{ color: energy < 0 ? "var(--accent)" : "var(--danger)" }}>
                      {energy > 0 ? "+" : ""}
                      {energy.toFixed(1)}
                    </td>
                    <td>{Number(r.time).toFixed(1)}</td>
                    <td>{Number(r.money).toFixed(2)}</td>
                    <td>{r.occurrences}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
