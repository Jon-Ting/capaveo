"use client";

import { useState } from "react";

import { formatEnergy, formatHours, formatMoney } from "../lib/format";
import { useForecastSummary } from "../lib/forecast";
import { formatPeriod } from "../lib/period";
import type {
  ForecastAssessment,
  ForecastGranularity,
  ForecastPeriod,
  ForecastStatus,
  ResourceKey,
} from "../lib/types";
import { Loading } from "./Loading";
import { QueryError } from "./QueryState";

const GRANULARITIES: ForecastGranularity[] = ["day", "week", "month"];
const PERIOD_OPTIONS = [4, 8, 12];

// Capitalize a select-option label while leaving its underlying value untouched.
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const RESOURCE_LABELS: Record<ResourceKey, string> = {
  time: "Time",
  energy: "Energy",
  money: "Money",
};
const STATUS_RANK: Record<ForecastStatus, number> = {
  over: 6,
  near: 5,
  heavy: 4,
  building: 3,
  within: 2,
  manageable: 2,
  restorative: 1,
};
const STATUS_COLOR: Record<ForecastStatus, string> = {
  over: "var(--danger)",
  near: "#c66a1f",
  heavy: "#c66a1f",
  building: "var(--muted)",
  within: "var(--accent)",
  manageable: "var(--accent)",
  restorative: "#2da05a",
};
// Status words shown to the user. "building" can't be read as "no time left".
const STATUS_LABELS: Record<ForecastStatus, string> = {
  over: "over",
  near: "near",
  heavy: "heavy",
  building: "building baseline",
  within: "within",
  manageable: "manageable",
  restorative: "restorative",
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
  return `${RESOURCE_LABELS[assessment.resource_key]} ${STATUS_LABELS[assessment.status]}${tag}`;
}

// Format a resource value with the right units (time -> hours, money ->
// currency, energy -> score) so amounts and anchors read consistently.
function formatResource(resource: ResourceKey, value: number): string {
  if (resource === "money") return formatMoney(value);
  if (resource === "time") return formatHours(value);
  return formatEnergy(value);
}

const ANCHOR_PREFIX: Record<ForecastAssessment["basis"], string> = {
  budget: "Budget",
  sustainable: "Sustainable",
  baseline: "Recent average",
  building: "Recent average",
};

function anchorLabel(assessment: ForecastAssessment): string {
  if (assessment.basis === "building" || assessment.anchor === null) {
    return "Building your baseline — a few more periods of history needed.";
  }
  const prefix = ANCHOR_PREFIX[assessment.basis];
  return `${prefix}: ${formatResource(assessment.resource_key, Number(assessment.anchor))}`;
}

export function ForecastSummaryPanel() {
  const [granularity, setGranularity] = useState<ForecastGranularity>("week");
  const [periods, setPeriods] = useState(8);
  const [selectedPeriod, setSelectedPeriod] = useState<string | null>(null);
  const { data, isLoading, isError, refetch } = useForecastSummary(granularity, periods);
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
                  {capitalize(option)}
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
        <Loading />
      ) : isError ? (
        <QueryError message="Couldn't load the forecast." onRetry={refetch} />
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
                  aria-label={`${formatPeriod(period.period, granularity)}: ${assessmentLabel(
                    driving
                  )}`}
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
                  <strong style={{ display: "block" }}>
                    {formatPeriod(period.period, granularity)}
                  </strong>
                  <span style={{ fontSize: "0.78rem" }}>{assessmentLabel(driving)}</span>
                </button>
              );
            })}
          </div>

          {selected && (
            <div aria-live="polite">
              <h3 style={{ marginBottom: "0.5rem" }}>
                {formatPeriod(selected.period, granularity)}
              </h3>
              <div className="totals-row">
                <div>
                  <div className="totals-num">{formatHours(Number(selected.totals.time))}</div>
                  <div className="totals-label">hours</div>
                </div>
                <div>
                  <div className="totals-num">{formatEnergy(Number(selected.totals.energy))}</div>
                  <div className="totals-label">net energy</div>
                  <div
                    className="totals-split"
                    title="Draining and restorative energy that make up the net."
                  >
                    <span style={{ color: "var(--danger, #d33333)" }}>
                      {formatEnergy(Number(selected.totals.energy_draining ?? 0), { signed: true })}{" "}
                      drain
                    </span>
                    {" / "}
                    <span style={{ color: "#2da05a" }}>
                      {formatEnergy(Number(selected.totals.energy_restorative ?? 0))} recovery
                    </span>
                  </div>
                </div>
                <div>
                  <div className="totals-num">{formatMoney(Number(selected.totals.money))}</div>
                  <div className="totals-label">money</div>
                </div>
              </div>
              <p className="hint">
                <strong>Signal</strong> is the resource and how its load looks. <strong>Anchor</strong>{" "}
                is what that load is compared against — your budget, or your recent average when no
                budget is set.
              </p>
              <table className="breakdown">
                <thead>
                  <tr>
                    <th title="The resource (time, energy or money) and its status.">Signal</th>
                    <th title="Scheduled load for this period.">Load</th>
                    <th title="What the load is compared against: your budget, or your recent average.">
                      Anchor
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {selected.assessments.map((assessment) => (
                    <tr key={`${assessment.resource_key}-${assessment.tag ?? "global"}`}>
                      <td style={{ color: STATUS_COLOR[assessment.status] }}>
                        {assessmentLabel(assessment)}
                      </td>
                      <td>{formatResource(assessment.resource_key, Number(assessment.amount))}</td>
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
