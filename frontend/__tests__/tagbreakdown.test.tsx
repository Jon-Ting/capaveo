import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { rollupByTag } from "../lib/tagbreakdown";
import type { AggregateBucket } from "../lib/types";

function tb(tag: string, time: string, energy: string, money: string) {
  return { tag, totals: { time, energy, money } };
}

describe("rollupByTag", () => {
  it("sums each tag across buckets and sorts by |energy|", () => {
    const buckets: AggregateBucket[] = [
      {
        period: "w1",
        totals: { time: "0", energy: "0", money: "0" },
        by_tag: [tb("Family", "2", "5", "10"), tb("Work", "1", "-1", "0")],
      },
      {
        period: "w2",
        totals: { time: "0", energy: "0", money: "0" },
        by_tag: [tb("Family", "1", "3", "5")],
      },
    ];
    const rows = rollupByTag(buckets);
    expect(rows[0].tag).toBe("Family"); // |8| > |1|
    expect(rows[0].energy).toBe(8);
    expect(rows[0].time).toBe(3);
    expect(rows[0].money).toBe(15);
  });

  it("returns empty for buckets without breakdowns", () => {
    expect(
      rollupByTag([{ period: "w", totals: { time: "0", energy: "0", money: "0" }, by_tag: null }])
    ).toEqual([]);
  });
});

// Component render with mocked aggregates.
vi.mock("../lib/aggregates", () => ({
  useAggregates: () => ({
    data: [
      {
        period: "w1",
        totals: { time: "0", energy: "0", money: "0" },
        by_tag: [{ tag: "Family", totals: { time: "3", energy: "8", money: "15" } }],
      },
    ],
    isLoading: false,
  }),
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

import { TagBreakdown } from "../components/TagBreakdown";

describe("TagBreakdown component", () => {
  it("renders a row per tag with totals", () => {
    render(<TagBreakdown />);
    expect(screen.getByRole("heading", { name: /load by tag/i })).toBeInTheDocument();
    expect(screen.getByText("Family")).toBeInTheDocument();
    expect(screen.getByText("8.0")).toBeInTheDocument(); // energy
    expect(screen.getByText("15.00")).toBeInTheDocument(); // money
  });
});
