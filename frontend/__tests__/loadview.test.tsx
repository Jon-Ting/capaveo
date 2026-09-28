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

const defaultBuckets = [
  {
    period: "2026-02-02",
    totals: { time: "1.0", energy: "-3", money: "0" },
    rolling: { time: "1.0", energy: "-3", money: "0" },
    by_tag: null,
  },
  {
    period: "2026-02-09",
    totals: { time: "3.5", energy: "5", money: "0" },
    rolling: { time: "4.5", energy: "2", money: "0" },
    by_tag: null,
  },
];

// Mutable module state so individual tests can vary the aggregate/budget mocks.
let mockBuckets: unknown[] = defaultBuckets;
let mockBudgets: unknown[] = [];
let lastRollingWindow: number | null = null;

vi.mock("../lib/aggregates", () => ({
  useAggregates: (
    _s: string,
    _e: string,
    _g: string,
    _grp: boolean,
    rollingWindow: number | null
  ) => {
    lastRollingWindow = rollingWindow;
    return { data: mockBuckets, isLoading: false };
  },
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

vi.mock("../lib/budgets", () => ({
  useBudgets: () => ({ data: mockBudgets }),
}));

import { fireEvent } from "@testing-library/react";

import { beforeEach } from "vitest";

import { LoadView } from "../components/LoadView";

describe("LoadView", () => {
  beforeEach(() => {
    // Reset mutable mock state between tests.
    mockBuckets = defaultBuckets;
    mockBudgets = [];
  });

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

  it("passes the selected rolling window through to the aggregates hook", () => {
    lastRollingWindow = null;
    render(<LoadView />);
    // Default is off -> null.
    expect(lastRollingWindow).toBeNull();
    // The "Rolling" select is the third combobox (resource, per, rolling, scale).
    const selects = screen.getAllByRole("combobox");
    fireEvent.change(selects[2], { target: { value: "7" } });
    expect(lastRollingWindow).toBe(7);
  });

  it("switches to absolute scale and notes the missing budget in the legend", () => {
    render(<LoadView />);
    // Default legend is relative.
    expect(screen.getByText(/scaled to this view/i)).toBeInTheDocument();
    // The "Scale" select is the fourth combobox.
    const selects = screen.getAllByRole("combobox");
    fireEvent.change(selects[3], { target: { value: "absolute" } });
    // No budget mocked -> absolute falls back to view max, with a clear note.
    expect(screen.getByText(/no budget set/i)).toBeInTheDocument();
  });

  it("counts tag-scoped breaches even with no global budget", () => {
    // A tag-scoped energy breach in one period; no global (untagged) budget exists.
    mockBuckets = [
      {
        period: "2026-02-02",
        totals: { time: "1.0", energy: "8", money: "0" },
        by_tag: null,
        breaches: [
          { period: "2026-02-02", resource_key: "energy", tag: "Family", limit: "3", actual: "8", overage: "5" },
        ],
      },
      {
        period: "2026-02-09",
        totals: { time: "1.0", energy: "1", money: "0" },
        by_tag: null,
        breaches: null,
      },
    ];
    mockBudgets = [
      { id: "b1", resource_key: "energy", granularity: "week", limit_amount: "3", tag_id: "t1" },
    ];
    render(<LoadView />);
    // One period over budget, surfaced even though there's no global budget line.
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByText(/over budget/i)).toBeInTheDocument();
  });
});
