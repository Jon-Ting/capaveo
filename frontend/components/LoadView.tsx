"use client";

import { useMemo, useState } from "react";
import {
  Bar,
  Cell,
  ComposedChart,
  LabelList,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LabelProps } from "recharts";

import { RESOURCE_LABELS, useAggregates, type Granularity } from "../lib/aggregates";
import { useBudgets } from "../lib/budgets";
import { useDateRange } from "../lib/dateRange";
import { formatEnergy, formatHours, formatMoney } from "../lib/format";
import { formatPeriod } from "../lib/period";
import {
  amountFor,
  intensityColor,
  legendStops,
  scalingAnchor,
  swatchColor,
  type ScalingMode,
} from "../lib/intensity";
import type { AggregateBucket, ResourceKey } from "../lib/types";
import { Loading } from "./Loading";
import { QueryError } from "./QueryState";
import { RangeLabel } from "./RangeLabel";

const RESOURCES: ResourceKey[] = ["time", "energy", "money"];

// Capitalize a select-option label while leaving its underlying value untouched.
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

// Format a load value in its resource's units (money -> currency, time ->
// hours, energy -> score) so the same value reads consistently everywhere.
function formatResource(resource: ResourceKey, value: number): string {
  if (resource === "money") return formatMoney(value);
  if (resource === "time") return formatHours(value);
  return formatEnergy(value);
}
const GRANULARITIES: Granularity[] = ["day", "week", "month", "year"];
// Rolling window is expressed in trailing buckets at the current granularity.
const ROLLING_OPTIONS = [
  { label: "Off", value: 0 },
  { label: "3", value: 3 },
  { label: "7", value: 7 },
];

// A non-color cue for over-budget bars: a ⚠ marker drawn above the bar, so a
// breach is perceivable without relying on the red outline alone (WCAG 1.4.1).
function BreachMarker(props: LabelProps) {
  const { x, y, width, value } = props;
  if (!value || x == null || width == null || y == null) return null;
  const cx = Number(x) + Number(width) / 2;
  return (
    <text
      x={cx}
      y={Number(y) - 4}
      textAnchor="middle"
      fontSize={12}
      fill="var(--danger, #d33333)"
    >
      ⚠
    </text>
  );
}

export function LoadView() {
  const win = useDateRange();
  const [resource, setResource] = useState<ResourceKey>("energy");
  const [granularity, setGranularity] = useState<Granularity>("week");
  const [rollingWindow, setRollingWindow] = useState(0);
  const [scaleMode, setScaleMode] = useState<ScalingMode>("relative");
  const { data: buckets, isLoading, isError, refetch } = useAggregates(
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
  // Every period in the window comes back, empty ones as zeros, so the window has no
  // events only when no period has an occurrence.
  const noEvents = rows.every((b) => b.occurrence_count === 0);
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

  const chartData = rows.map((b) => {
    const breached = isBreached(b);
    return {
      period: b.period,
      value: amountFor(b, resource),
      actual: actualFor(b),
      rolling: rollingFor(b),
      breached,
      // Drives the visible ⚠ marker on over-budget bars (non-color cue).
      breachMark: breached ? "⚠" : "",
    };
  });
  const breachCount = chartData.filter((d) => d.breached).length;
  const anyBreaches = breachCount > 0;
  const anyActuals = chartData.some((d) => d.actual !== null);
  const showRolling = rollingWindow > 0 && chartData.some((d) => d.rolling !== null);
  // The API averages the last N periods, counting periods without events as zero. The
  // legend, chart tooltip, screen-reader table, hint and control all describe it in the
  // current granularity's units ("last 3 weeks"), from these strings.
  const units = `${granularity}s`;
  const rollingLabel = `rolling average (last ${rollingWindow} ${units})`;
  const zeroNote = `${units} without events count as zero`;

  const total = chartData.reduce((s, r) => s + r.value, 0);
  // Energy is signed: alongside the net, show the window's total draining (sum of
  // positive occurrences) and total restorative (sum of negative). Time/money have
  // no such split, so this only shows for energy.
  const energyDrain =
    resource === "energy" ? rows.reduce((s, b) => s + Number(b.totals.energy_draining ?? 0), 0) : 0;
  const energyRecovery =
    resource === "energy"
      ? rows.reduce((s, b) => s + Number(b.totals.energy_restorative ?? 0), 0)
      : 0;
  // "Heaviest" means the most demanding/draining period, so pick the largest
  // actual load (max by value), not by magnitude. For signed energy that's the
  // most positive (draining) bucket — a strongly negative (restorative) period
  // must never be reported as heaviest. Time/money are non-negative, so
  // max-by-value equals max-by-magnitude there.
  const peak = chartData.reduce(
    (best, r) => (r.value > best.value ? r : best),
    { period: "—", value: 0 }
  );

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <div className="load-header">
        <div>
          <h2 style={{ margin: 0 }}>Resource load</h2>
          <RangeLabel />
        </div>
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
                  {capitalize(g)}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-label">
            Rolling
            <select
              value={rollingWindow}
              onChange={(e) => setRollingWindow(Number(e.target.value))}
              title={`Rolling average over the last N ${units}; ${zeroNote}.`}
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
              <option value="relative">Relative</option>
              <option value="absolute">Absolute</option>
            </select>
          </label>
        </div>
      </div>

      {isLoading ? (
        <Loading />
      ) : isError ? (
        <QueryError message="Couldn't load resource data." onRetry={refetch} />
      ) : noEvents ? (
        <p style={{ color: "var(--muted)" }}>No events in this window yet.</p>
      ) : (
        <>
          <div className="totals-row">
            <div>
              <div className="totals-num">{formatResource(resource, total)}</div>
              <div className="totals-label">
                {resource === "energy" ? "net energy" : `total ${resource}`}
              </div>
              {resource === "energy" && (
                <div className="totals-split" title="Draining and restorative energy that make up the net.">
                  <span style={{ color: "var(--danger, #d33333)" }}>
                    {formatEnergy(energyDrain, { signed: true })} drain
                  </span>
                  {" / "}
                  <span style={{ color: "#2da05a" }}>
                    {formatEnergy(energyRecovery)} recovery
                  </span>
                </div>
              )}
            </div>
            <div>
              <div className="totals-num">{formatResource(resource, peak.value)}</div>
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

          {showRolling && (
            <p className="hint">
              The line is the rolling average over the last {rollingWindow} {units}; {zeroNote}.
            </p>
          )}

          <div
            style={{ width: "100%", height: 260 }}
            role="img"
            aria-label={
              `Resource load chart. Total ${resource}: ${formatResource(resource, total)}. ` +
              `Heaviest ${granularity} ${peak.period}: ${formatResource(resource, peak.value)}. ` +
              `${chartData.length} ${granularity}s shown.`
            }
          >
            <ResponsiveContainer>
              <ComposedChart data={chartData} margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
                <XAxis
                  dataKey="period"
                  tick={{ fontSize: 11 }}
                  tickFormatter={(p: string) => formatPeriod(p, granularity)}
                />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip
                  labelFormatter={(p) => formatPeriod(String(p), granularity)}
                  formatter={(value: number | string) => formatResource(resource, Number(value))}
                />
                {(anyActuals || showRolling) && <Legend />}
                <ReferenceLine y={0} stroke="#999" />
                {budgetLimit != null && (
                  <ReferenceLine
                    y={budgetLimit}
                    stroke="#d33333"
                    strokeDasharray="4 3"
                    label={{
                      value: `budget ${formatResource(resource, budgetLimit)}`,
                      position: "right",
                      fontSize: 10,
                    }}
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
                  {anyBreaches && (
                    <LabelList dataKey="breachMark" content={BreachMarker} />
                  )}
                </Bar>
                {anyActuals && (
                  <Bar dataKey="actual" name="actual" fill="#666" fillOpacity={0.55} />
                )}
                {showRolling && (
                  <Line
                    type="monotone"
                    dataKey="rolling"
                    name={rollingLabel}
                    stroke="#111"
                    strokeWidth={2}
                    dot={false}
                  />
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>

          <table className="sr-only">
            <caption>
              {`Resource load (${resource}) per ${granularity}`}
            </caption>
            <thead>
              <tr>
                <th scope="col">{granularity}</th>
                <th scope="col">estimated {resource}</th>
                {anyActuals && <th scope="col">actual {resource}</th>}
                {showRolling && <th scope="col">{rollingLabel}</th>}
                {anyBreaches && <th scope="col">over budget</th>}
              </tr>
            </thead>
            <tbody>
              {chartData.map((d) => (
                <tr key={d.period}>
                  <th scope="row">{d.period}</th>
                  <td>{formatResource(resource, d.value)}</td>
                  {anyActuals && (
                    <td>{d.actual === null ? "—" : formatResource(resource, d.actual)}</td>
                  )}
                  {showRolling && (
                    <td>{d.rolling === null ? "—" : formatResource(resource, d.rolling)}</td>
                  )}
                  {anyBreaches && <td>{d.breached ? "yes" : "no"}</td>}
                </tr>
              ))}
            </tbody>
          </table>

          <div className="legend">
            {legendStops(Math.round(max), resource).map((s) => (
              <span key={s.label} className="legend-item">
                <span
                  className="legend-swatch"
                  style={{ background: swatchColor(s.color) }}
                />
                {s.label}
              </span>
            ))}
            <span className="legend-note">
              {scaleMode === "absolute" && budgetLimit != null
                ? `scaled to budget (${formatResource(resource, budgetLimit)})`
                : scaleMode === "absolute"
                  ? "absolute (no budget set — using view max)"
                  : "scaled to this view"}
            </span>
            {anyBreaches && (
              <span className="legend-item">
                <span aria-hidden="true">⚠</span>
                over budget
              </span>
            )}
          </div>
        </>
      )}
    </div>
  );
}
