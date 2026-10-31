import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { rollupByTag } from "../lib/tagbreakdown";
import type { AggregateBucket } from "../lib/types";

function tb(tag: string, time: string, energy: string, money: string) {
  return { tag, totals: { time, energy, money } };
}

// A breakdown row as the API sends it: variance covers only the occurrences with an actual.
function tbWithActual(
  tag: string,
  energy: string,
  energyActual: string | null,
  energyVariance: string | null
) {
  return {
    tag,
    totals: { time: "0", energy, money: "0" },
    actual: { energy: energyActual, money: null },
    variance: { energy: energyVariance, money: null },
  };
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

  it("computes energy variance only where an actual was logged", () => {
    const buckets: AggregateBucket[] = [
      {
        period: "w1",
        totals: { time: "0", energy: "0", money: "0" },
        by_tag: [tbWithActual("Family", "5", "7", "2"), tbWithActual("Work", "3", null, null)],
      },
    ];
    const rows = rollupByTag(buckets);
    const byTag = Object.fromEntries(rows.map((r) => [r.tag, r]));
    expect(byTag.Family.energyActual).toBe(7);
    expect(byTag.Family.energyVariance).toBe(2); // 7 - 5
    // Work logged no actual -> absent, not zero.
    expect(byTag.Work.energyActual).toBeNull();
    expect(byTag.Work.energyVariance).toBeNull();
  });

  it("sums per-week variance instead of subtracting estimates that have no actual", () => {
    // Week 1: one logged miss of +4 (estimate 2, actual 6) next to an unlogged estimate of 5.
    // Week 2: no actuals, estimate 3.
    const buckets: AggregateBucket[] = [
      {
        period: "w1",
        totals: { time: "0", energy: "0", money: "0" },
        by_tag: [tbWithActual("work", "7", "6", "4")],
      },
      {
        period: "w2",
        totals: { time: "0", energy: "0", money: "0" },
        by_tag: [tbWithActual("work", "3", null, null)],
      },
    ];
    const [work] = rollupByTag(buckets);
    expect(work.energy).toBe(10);
    expect(work.energyActual).toBe(6);
    expect(work.energyVariance).toBe(4); // not 6 - 10
  });
});

// Component render with mocked aggregates.
vi.mock("../lib/aggregates", () => ({
  useAggregates: () => ({
    data: [
      {
        period: "w1",
        totals: { time: "0", energy: "0", money: "0" },
        by_tag: [
          {
            tag: "Family",
            totals: { time: "3", energy: "8", money: "15" },
            actual: { energy: "10", money: null },
            variance: { energy: "2", money: null },
          },
        ],
      },
    ],
    isLoading: false,
  }),
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

import { TagBreakdown } from "../components/TagBreakdown";

describe("TagBreakdown component", () => {
  it("renders a row per tag with totals and energy variance", () => {
    render(<TagBreakdown />);
    expect(screen.getByRole("heading", { name: /load by tag/i })).toBeInTheDocument();
    expect(screen.getByText("Family")).toBeInTheDocument();
    expect(screen.getByText("8.0")).toBeInTheDocument(); // energy
    expect(screen.getByText("$15.00")).toBeInTheDocument(); // money
    // Energy variance = actual(10) - estimated(8) = +2.0
    expect(screen.getByText("+2.0")).toBeInTheDocument();
  });

  it("frames itself as the full view and points to the people-category slice below", () => {
    render(<TagBreakdown />);
    expect(screen.getByText(/across every tag/i)).toBeInTheDocument();
    expect(screen.getByText(/who's draining you/i)).toBeInTheDocument();
  });
});
