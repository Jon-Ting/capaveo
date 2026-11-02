"use client";

import { useMemo } from "react";
import {
  Bar,
  BarChart,
  Cell,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { useDateRange } from "../lib/dateRange";
// Match the forecast/load status colours: restorative green, draining orange.
const RESTORATIVE = "#2da05a";
const DRAINING = "#c66a1f";

// Colour a people-category bar by direction: restorative (energy < 0) vs draining.
export function energyColor(value: number): string {
  return value < 0 ? RESTORATIVE : DRAINING;
}

import { formatEnergy, formatHours, formatMoney } from "../lib/format";
import { usePeopleLoad } from "../lib/peopleLoad";
import { Loading } from "./Loading";
import { QueryError } from "./QueryState";
import { RangeLabel } from "./RangeLabel";

export function PeopleLoadPanel() {
  const win = useDateRange();
  const { data, isLoading, isError, refetch } = usePeopleLoad(win.start, win.end);

  const rows = data?.rows ?? [];
  const chart = useMemo(
    () => rows.map((r) => ({ tag: r.tag, value: Number(r.energy) })),
    [rows]
  );

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <h2 style={{ marginTop: 0 }}>Who&apos;s draining you</h2>
        <RangeLabel />
      </div>
      <p style={{ color: "var(--muted)", marginTop: "-0.25rem" }}>
        The people-category slice of “Load by tag” above — only “people”-kind tags, ranked by the
        energy they&apos;ll cost. A positive (+) value is draining; a negative (−) value is
        restorative.
      </p>

      {isLoading ? (
        <Loading />
      ) : isError ? (
        <QueryError message="Couldn't load people-category load." onRetry={refetch} />
      ) : rows.length === 0 ? (
        <p style={{ color: "var(--muted)" }}>
          No people-category load in this window. Tag events with a “people”-kind tag to see which
          categories cost you the most.
        </p>
      ) : (
        <>
          <div
            style={{ width: "100%", height: Math.max(160, rows.length * 44) }}
            role="img"
            aria-label="People-category energy load, ranked. Full values in the adjacent table."
            aria-describedby="people-load-table"
          >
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
                    <Cell key={d.tag} fill={energyColor(d.value)} />
                  ))}
                  {/* Signed value label: a non-color cue for draining (+) vs
                      restorative (−), so direction isn't encoded by color alone. */}
                  <LabelList
                    dataKey="value"
                    position="right"
                    fontSize={11}
                    formatter={(v: number) => formatEnergy(v, { signed: true })}
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <table className="breakdown" id="people-load-table">
            <caption className="sr-only">
              People-category load by energy, time, money, and event count
            </caption>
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
                      {formatEnergy(energy, { signed: true })}
                    </td>
                    <td>{formatHours(Number(r.time))}</td>
                    <td>{formatMoney(Number(r.money))}</td>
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
