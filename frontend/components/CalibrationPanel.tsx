"use client";

import { useMemo } from "react";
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

import { useCalibration, type CalibrationReport } from "../lib/calibration";
import type { ResourceKey } from "../lib/types";

// Positive signed error means actuals exceeded estimates -> under-estimating.
function biasLabel(meanSignedError: number): string {
  if (meanSignedError > 0) return "under-estimating";
  if (meanSignedError < 0) return "over-estimating";
  return "on target";
}

function pct(raw: string | null): string {
  return raw === null ? "—" : `${(Number(raw) * 100).toFixed(0)}%`;
}

// Per-tag energy bias, sorted so the largest miss (either direction) is most visible.
function tagEnergyBias(report: CalibrationReport) {
  return report.by_tag
    .map((t) => {
      const energy = t.stats.find((s) => s.resource_key === "energy");
      return energy ? { tag: t.tag, value: Number(energy.mean_signed_error) } : null;
    })
    .filter((r): r is { tag: string; value: number } => r !== null)
    .sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
}

export function CalibrationPanel() {
  const { data: report, isLoading } = useCalibration();
  const tagBias = useMemo(() => (report ? tagEnergyBias(report) : []), [report]);

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Estimation calibration</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        How your estimates compare to logged actuals. Positive bias means you under-estimate.
      </p>

      {isLoading ? (
        <p>Loading…</p>
      ) : !report || report.by_resource.length === 0 ? (
        <p style={{ color: "var(--muted)" }}>
          Not enough data yet — log actuals on some events to see your estimation bias.
        </p>
      ) : (
        <>
          <table className="breakdown">
            <thead>
              <tr>
                <th>Resource</th>
                <th>Samples</th>
                <th>Avg error</th>
                <th>Avg % error</th>
                <th>Bias</th>
              </tr>
            </thead>
            <tbody>
              {report.by_resource.map((s) => {
                const err = Number(s.mean_signed_error);
                return (
                  <tr key={s.resource_key}>
                    <td>{s.resource_key}</td>
                    <td>{s.sample_count}</td>
                    <td style={{ color: err > 0 ? "var(--danger)" : "var(--accent)" }}>
                      {err > 0 ? "+" : ""}
                      {err.toFixed(1)}
                    </td>
                    <td>{pct(s.mean_pct_error)}</td>
                    <td>{biasLabel(err)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          {tagBias.length > 0 && (
            <>
              <h3 style={{ marginBottom: 0 }}>Energy bias by tag</h3>
              <div style={{ width: "100%", height: 220 }}>
                <ResponsiveContainer>
                  <BarChart
                    data={tagBias}
                    layout="vertical"
                    margin={{ top: 8, right: 16, bottom: 8, left: 40 }}
                  >
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis type="category" dataKey="tag" tick={{ fontSize: 11 }} width={80} />
                    <Tooltip />
                    <ReferenceLine x={0} stroke="#999" />
                    <Bar dataKey="value" name="avg energy error">
                      {tagBias.map((d) => (
                        <Cell
                          key={d.tag}
                          fill={d.value > 0 ? "#d33333" : "#2da05a"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
