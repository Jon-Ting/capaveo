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

import { useCalibration, type CalibrationReport } from "../lib/calibration";
import { formatEnergy, formatHours, formatMoney } from "../lib/format";
import type { ResourceKey } from "../lib/types";
import { Loading } from "./Loading";
import { QueryError } from "./QueryState";

// Positive signed error means actuals exceeded estimates -> under-estimating.
function biasLabel(meanSignedError: number): string {
  if (meanSignedError > 0) return "under-estimating";
  if (meanSignedError < 0) return "over-estimating";
  return "on target";
}

function pct(raw: string | null): string {
  return raw === null ? "—" : `${(Number(raw) * 100).toFixed(0)}%`;
}

// Average estimation error is in the resource's own units. Keep the leading
// "+" cue (under-estimating) for the unitless resources; currency carries its
// own sign/symbol.
function formatError(resource: ResourceKey, value: number): string {
  if (resource === "money") return formatMoney(value);
  if (resource === "time") return formatHours(value, { unit: true });
  return formatEnergy(value, { signed: true });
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
  const { data: report, isLoading, isError, refetch } = useCalibration();
  const tagBias = useMemo(() => (report ? tagEnergyBias(report) : []), [report]);

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Estimation calibration</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        How your estimates compare to logged actuals. Positive bias means you under-estimate.
      </p>

      {isLoading ? (
        <Loading />
      ) : isError ? (
        <QueryError message="Couldn't load calibration data." onRetry={refetch} />
      ) : !report || report.by_resource.length === 0 ? (
        <p style={{ color: "var(--muted)" }}>
          Not enough data yet — log actuals on some events to see your estimation bias.
        </p>
      ) : (
        <>
          <table className="breakdown">
            <caption className="sr-only">
              Estimation bias per resource: samples, average error, percent error, and bias direction
            </caption>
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
                      {formatError(s.resource_key, err)}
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
              <p style={{ color: "var(--muted)", margin: "0.25rem 0" }}>
                A positive (+) value means you under-estimate; a negative (−) value means you
                over-estimate.
              </p>
              <div
                style={{ width: "100%", height: 220 }}
                role="img"
                aria-label="Average energy estimation error by tag. Full values in the adjacent table."
                aria-describedby="calibration-tag-bias-table"
              >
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
                      {/* Signed label: a non-color cue for under- (+) vs
                          over-estimating (−) bias, not color alone. */}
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
              <table className="sr-only" id="calibration-tag-bias-table">
                <caption>Average energy estimation error by tag</caption>
                <thead>
                  <tr>
                    <th scope="col">Tag</th>
                    <th scope="col">Avg energy error</th>
                  </tr>
                </thead>
                <tbody>
                  {tagBias.map((d) => (
                    <tr key={d.tag}>
                      <th scope="row">{d.tag}</th>
                      <td>{formatEnergy(d.value, { signed: true })}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </>
      )}
    </div>
  );
}
