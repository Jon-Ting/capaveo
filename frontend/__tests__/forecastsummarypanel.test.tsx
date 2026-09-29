import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ForecastSummary } from "../lib/types";

let mockSummary: ForecastSummary | null = null;
let mockLoading = false;
let lastGranularity: string | null = null;
let lastPeriods: number | null = null;

vi.mock("../lib/forecast", () => ({
  useForecastSummary: (granularity: string, periods: number) => {
    lastGranularity = granularity;
    lastPeriods = periods;
    return { data: mockSummary, isLoading: mockLoading };
  },
}));

import { ForecastSummaryPanel } from "../components/ForecastSummaryPanel";

const SUMMARY: ForecastSummary = {
  granularity: "week",
  start: "2026-01-12T00:00:00+00:00",
  end: "2026-01-26T00:00:00+00:00",
  baseline: { time: "1", energy: "2", money: "0" },
  periods: [
    {
      period: "2026-01-12",
      totals: { time: "2", energy: "8", money: "10" },
      breaches: [],
      assessments: [
        { resource_key: "time", status: "manageable", basis: "baseline", tag: null, amount: "2", anchor: "1" },
        { resource_key: "energy", status: "near", basis: "budget", tag: null, amount: "8", anchor: "10" },
        { resource_key: "money", status: "manageable", basis: "baseline", tag: null, amount: "10", anchor: "0" },
      ],
    },
    {
      period: "2026-01-19",
      totals: { time: "3", energy: "12", money: "0" },
      breaches: [
        { period: "2026-01-19", resource_key: "energy", tag: null, limit: "10", actual: "12", overage: "2" },
      ],
      assessments: [
        { resource_key: "time", status: "manageable", basis: "baseline", tag: null, amount: "3", anchor: "1" },
        { resource_key: "energy", status: "over", basis: "budget", tag: null, amount: "12", anchor: "10" },
        { resource_key: "money", status: "manageable", basis: "baseline", tag: null, amount: "0", anchor: "0" },
      ],
    },
  ],
};

describe("ForecastSummaryPanel", () => {
  beforeEach(() => {
    mockSummary = SUMMARY;
    mockLoading = false;
    lastGranularity = null;
    lastPeriods = null;
  });

  it("defaults to an eight-week forecast and shows the driving capacity signal", () => {
    render(<ForecastSummaryPanel />);
    expect(lastGranularity).toBe("week");
    expect(lastPeriods).toBe(8);
    expect(screen.getByRole("heading", { name: /upcoming capacity/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /2026-01-12: energy near/i })).toBeInTheDocument();
  });

  it("selects a period tile and reveals its detailed totals and assessment", () => {
    render(<ForecastSummaryPanel />);
    fireEvent.click(screen.getByRole("button", { name: /2026-01-19: energy over/i }));

    expect(screen.getByRole("heading", { name: "2026-01-19" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /2026-01-19: energy over/i })).toHaveAttribute(
      "aria-pressed",
      "true"
    );
    expect(screen.getByText("Budget: 10.0")).toBeInTheDocument();
  });

  it("updates the forecast query when controls change", () => {
    render(<ForecastSummaryPanel />);
    fireEvent.change(screen.getByLabelText("Per"), { target: { value: "month" } });
    expect(lastGranularity).toBe("month");
    fireEvent.change(screen.getByLabelText("Periods"), { target: { value: "12" } });
    expect(lastPeriods).toBe(12);
  });

  it("explains the Signal and Anchor jargon so a first-time user can read the table", () => {
    render(<ForecastSummaryPanel />);
    const hint = screen.getByText(/is what that load is compared against/i);
    expect(hint).toHaveTextContent(/Signal/);
    expect(hint).toHaveTextContent(/Anchor/);
    expect(hint).toHaveTextContent(/budget/i);
    expect(hint).toHaveTextContent(/recent average/i);
  });

  it("shows an empty state when every upcoming bucket is zero", () => {
    mockSummary = { ...SUMMARY, periods: SUMMARY.periods.map((period) => ({ ...period, totals: { time: "0", energy: "0", money: "0" } })) };
    render(<ForecastSummaryPanel />);
    expect(screen.getByText(/no scheduled load in the next/i)).toBeInTheDocument();
  });
});
