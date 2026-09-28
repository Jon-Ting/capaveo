"use client";

import { useState } from "react";

import { useForecastSummary } from "../lib/forecast";
import type {
  ForecastAssessment,
  ForecastGranularity,
  ForecastPeriod,
  ForecastStatus,
  ResourceKey,
} from "../lib/types";

const GRANULARITIES: ForecastGranularity[] = ["day", "week", "month"];
const PERIOD_OPTIONS = [4, 8, 12];
const RESOURCE_LABELS: Record<ResourceKey, string> = {
  time: "Time",
  energy: "Energy",
  money: "Money",
};
const STATUS_RANK: Record<ForecastStatus, number> = {
  over: 6,
  near: 5,
  heavy: 4,
  unavailable: 3,
  within: 2,
  manageable: 2,
  restorative: 1,
};
const STATUS_COLOR: Record<ForecastStatus, string> = {
  over: "var(--danger)",
  near: "#c66a1f",
  heavy: "#c66a1f",
  unavailable: "var(--muted)",
  within: "var(--accent)",
  manageable: "var(--accent)",
  restorative: "#2da05a",
};

function hasScheduledLoad(periods: ForecastPeriod[]): boolean {
  return periods.some((period) =>
    Object.values(period.totals).some((amount) => Number(amount) !== 0)
  );
}

function drivingAssessment(period: ForecastPeriod): ForecastAssessment {
  return period.assessments.reduce(
    (driving, assessment) =>
      STATUS_RANK[assessment.status] > STATUS_RANK[driving.status] ? assessment : driving
  );
}

function assessmentLabel(assessment: ForecastAssessment): string {
  const tag = assessment.tag ? ` (${assessment.tag})` : "";
  return `${RESOURCE_LABELS[assessment.resource_key]} ${assessment.status}${tag}`;
}

function anchorLabel(assessment: ForecastAssessment): string {
  if (assessment.anchor === null) return "No recent scheduled baseline yet.";
  const prefix = assessment.basis === "budget" ? "Budget" : "Recent average";
  return `${prefix}: ${Number(assessment.anchor).toFixed(1)}`;
}

export function ForecastSummaryPanel() {
  const [granularity, setGranularity] = useState<ForecastGranularity>("week");
  const [periods, setPeriods] = useState(8);
  const [selectedPeriod, setSelectedPeriod] = useState<string | null>(null);
  const { data, isLoading } = useForecastSummary(granularity, periods);
  const forecastPeriods = data?.periods ?? [];
  const selected =
    forecastPeriods.find((period) => period.period === selectedPeriod) ?? forecastPeriods[0];

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <div className="load-header">
        <div>
          <h2 style={{ margin: 0 }}>Upcoming capacity</h2>
          <p style={{ color: "var(--muted)", margin: "0.25rem 0 0" }}>
            Is the next stretch manageable? Budget signals take priority; otherwise compare with
            your recent scheduled load.
          </p>
        </div>
        <div className="load-controls">
          <label className="inline-label">
            Per
            <select
              value={granularity}
              onChange={(event) => {
                setGranularity(event.target.value as ForecastGranularity);
                setSelectedPeriod(null);
              }}
            >
              {GRANULARITIES.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            Periods
            <select
              value={periods}
              onChange={(event) => {
                setPeriods(Number(event.target.value));
                setSelectedPeriod(null);
              }}
            >
              {PERIOD_OPTIONS.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {isLoading ? (
        <p>Loading forecast…</p>
      ) : !data || !hasScheduledLoad(forecastPeriods) ? (
        <p style={{ color: "var(--muted)" }}>
          No scheduled load in the next {periods} {granularity}s yet.
        </p>
      ) : (
        <>
          <div
            aria-label="Upcoming period capacity"
            style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", marginBottom: "1rem" }}
          >
            {forecastPeriods.map((period) => {
              const driving = drivingAssessment(period);
              const selectedTile = selected?.period === period.period;
              return (
                <button
                  key={period.period}
                  type="button"
                  aria-label={`${period.period}: ${assessmentLabel(driving)}`}
                  aria-pressed={selectedTile}
                  onClick={() => setSelectedPeriod(period.period)}
                  style={{
                    background: STATUS_COLOR[driving.status],
                    boxShadow: selectedTile ? "0 0 0 3px #1b1b1f" : undefined,
                    flex: "1 1 105px",
                    minWidth: 105,
                    padding: "0.65rem",
                    textAlign: "left",
                  }}
                >
                  <strong style={{ display: "block" }}>{period.period}</strong>
                  <span style={{ fontSize: "0.78rem" }}>{assessmentLabel(driving)}</span>
                </button>
              );
            })}
          </div>

          {selected && (
            <div aria-live="polite">
              <h3 style={{ marginBottom: "0.5rem" }}>{selected.period}</h3>
              <div className="totals-row">
                <div>
                  <div className="totals-num">{Number(selected.totals.time).toFixed(1)}</div>
                  <div className="totals-label">hours</div>
                </div>
                <div>
                  <div className="totals-num">{Number(selected.totals.energy).toFixed(1)}</div>
                  <div className="totals-label">energy</div>
                </div>
                <div>
                  <div className="totals-num">{Number(selected.totals.money).toFixed(2)}</div>
                  <div className="totals-label">money</div>
                </div>
              </div>
              <table className="breakdown">
                <thead>
                  <tr>
                    <th>Signal</th>
                    <th>Load</th>
                    <th>Anchor</th>
                  </tr>
                </thead>
                <tbody>
                  {selected.assessments.map((assessment) => (
                    <tr key={`${assessment.resource_key}-${assessment.tag ?? "global"}`}>
                      <td style={{ color: STATUS_COLOR[assessment.status] }}>
                        {assessmentLabel(assessment)}
                      </td>
                      <td>{Number(assessment.amount).toFixed(1)}</td>
                      <td>{anchorLabel(assessment)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
