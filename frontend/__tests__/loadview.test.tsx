import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// Recharts' ResponsiveContainer needs a size; stub it to a fixed box.
vi.mock("recharts", async () => {
  const actual = await vi.importActual<typeof import("recharts")>("recharts");
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 600, height: 260 }}>{children}</div>
    ),
  };
});

const buckets = [
  { period: "2026-02-02", totals: { time: "1.0", energy: "-3", money: "0" }, by_tag: null },
  { period: "2026-02-09", totals: { time: "3.5", energy: "5", money: "0" }, by_tag: null },
];

vi.mock("../lib/aggregates", () => ({
  useAggregates: () => ({ data: buckets, isLoading: false }),
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

import { LoadView } from "../components/LoadView";

describe("LoadView", () => {
  it("renders totals and heaviest-period summary for energy", () => {
    render(<LoadView />);
    expect(screen.getByRole("heading", { name: /resource load/i })).toBeInTheDocument();
    // Total energy = -3 + 5 = 2.0
    expect(screen.getByText("2.0")).toBeInTheDocument();
    // Heaviest by magnitude = the +5 week (2026-02-09)
    expect(screen.getByText(/2026-02-09/)).toBeInTheDocument();
    // Legend describes the scale
    expect(screen.getByText(/scaled to this view/i)).toBeInTheDocument();
  });
});
