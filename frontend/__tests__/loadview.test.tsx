import { render, screen, within } from "@testing-library/react";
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
    totals: { time: "1.0", energy: "-3", money: "0", energy_draining: "0", energy_restorative: "-3" },
    rolling: { time: "1.0", energy: "-3", money: "0" },
    by_tag: null,
  },
  {
    period: "2026-02-09",
    totals: { time: "3.5", energy: "5", money: "0", energy_draining: "7", energy_restorative: "-2" },
    rolling: { time: "4.5", energy: "2", money: "0" },
    by_tag: null,
  },
];

// Mutable module state so individual tests can vary the aggregate/budget mocks.
let mockBuckets: unknown[] = defaultBuckets;
let mockBudgets: unknown[] = [];
let lastRollingWindow: number | null = null;
let lastStart: string | null = null;
let lastEnd: string | null = null;
let mockIsError = false;
const mockRefetch = vi.fn();

vi.mock("../lib/aggregates", () => ({
  useAggregates: (
    start: string,
    end: string,
    _g: string,
    _grp: boolean,
    rollingWindow: number | null
  ) => {
    lastRollingWindow = rollingWindow;
    lastStart = start;
    lastEnd = end;
    return {
      data: mockBuckets,
      isLoading: false,
      isError: mockIsError,
      refetch: mockRefetch,
    };
  },
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));

vi.mock("../lib/budgets", () => ({
  useBudgets: () => ({ data: mockBudgets }),
}));

import { fireEvent } from "@testing-library/react";

import { beforeEach } from "vitest";

import { DateRangeProvider } from "../lib/dateRange";
import { LoadView } from "../components/LoadView";

describe("LoadView", () => {
  beforeEach(() => {
    // Reset mutable mock state between tests.
    mockBuckets = defaultBuckets;
    mockBudgets = [];
    mockIsError = false;
    lastStart = null;
    lastEnd = null;
    mockRefetch.mockClear();
  });

  it("renders totals and heaviest-period summary for energy", () => {
    render(<LoadView />);
    expect(screen.getByRole("heading", { name: /resource load/i })).toBeInTheDocument();
    // Total energy = -3 + 5 = 2.0
    expect(screen.getByText("2.0")).toBeInTheDocument();
    // Heaviest = most draining (max by value) = the +5 week (2026-02-09). The
    // period also appears as a row header in the accessible data table, so match
    // at least the totals mention.
    expect(screen.getByText(/heaviest week \(2026-02-09\)/i)).toBeInTheDocument();
    // Legend describes the scale
    expect(screen.getByText(/scaled to this view/i)).toBeInTheDocument();
  });

  it("shows total draining and restorative energy next to the net", () => {
    render(<LoadView />);
    // Default resource is energy: net 2, drain +7 (0 + 7), recovery -5 (-3 + -2).
    expect(screen.getByText("net energy")).toBeInTheDocument();
    expect(screen.getByText(/\+7\.0 drain/)).toBeInTheDocument();
    expect(screen.getByText(/-5\.0 recovery/)).toBeInTheDocument();
  });

  it("omits the drain/recovery split for non-energy resources", () => {
    render(<LoadView />);
    // Switch resource to time (first select): no net-energy split shown.
    const selects = screen.getAllByRole("combobox");
    fireEvent.change(selects[0], { target: { value: "time" } });
    expect(screen.queryByText("net energy")).not.toBeInTheDocument();
    expect(screen.getByText("total time")).toBeInTheDocument();
  });

  it("reports the most draining period as heaviest, not a large restorative one", () => {
    // A strongly restorative week (-8) has the biggest magnitude but is NOT the
    // heaviest — the +5 draining week is. Guards against sign-blind max-by-|value|.
    mockBuckets = [
      {
        period: "2026-03-02",
        totals: { time: "1.0", energy: "-8", money: "0" },
        rolling: { time: "1.0", energy: "-8", money: "0" },
        by_tag: null,
      },
      {
        period: "2026-03-09",
        totals: { time: "3.5", energy: "5", money: "0" },
        rolling: { time: "4.5", energy: "-3", money: "0" },
        by_tag: null,
      },
    ];
    render(<LoadView />);
    // Heaviest is the +5 draining week, not the -8 restorative one.
    expect(screen.getByText(/heaviest week \(2026-03-09\)/i)).toBeInTheDocument();
    expect(screen.queryByText(/heaviest week \(2026-03-02\)/i)).not.toBeInTheDocument();
    // And the reported heaviest value is the positive load, never negative.
    const summary = screen.getByText(/heaviest week \(2026-03-09\)/i).parentElement;
    expect(within(summary!).getByText("5.0")).toBeInTheDocument();
  });

  it("passes the selected rolling window through to the aggregates hook", () => {
    lastRollingWindow = null;
    render(<LoadView />);
    // Default is off -> null.
    expect(lastRollingWindow).toBeNull();
    // Selects, in order: resource, per, rolling, scale.
    const selects = screen.getAllByRole("combobox");
    fireEvent.change(selects[2], { target: { value: "7" } });
    expect(lastRollingWindow).toBe(7);
  });

  it("switches to absolute scale and notes the missing budget in the legend", () => {
    render(<LoadView />);
    // Default legend is relative.
    expect(screen.getByText(/scaled to this view/i)).toBeInTheDocument();
    // Selects, in order: resource, per, rolling, scale.
    const selects = screen.getAllByRole("combobox");
    fireEvent.change(selects[3], { target: { value: "absolute" } });
    // No budget mocked -> absolute falls back to view max, with a clear note.
    expect(screen.getByText(/no budget set/i)).toBeInTheDocument();
  });

  it("shows the empty state when no period in the window has an event", () => {
    // The API returns every period of the window, so an event-free window is a run of
    // zero periods rather than an empty list.
    mockBuckets = ["2026-02-02", "2026-02-09"].map((period) => ({
      period,
      totals: { time: "0", energy: "0", money: "0" },
      occurrence_count: 0,
      by_tag: null,
    }));
    render(<LoadView />);
    expect(screen.getByText(/no events in this window yet/i)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("charts a window whose events carry no load instead of calling it empty", () => {
    mockBuckets = [
      {
        period: "2026-02-02",
        totals: { time: "0", energy: "0", money: "0" },
        occurrence_count: 1,
        by_tag: null,
      },
      {
        period: "2026-02-09",
        totals: { time: "0", energy: "0", money: "0" },
        occurrence_count: 0,
        by_tag: null,
      },
    ];
    render(<LoadView />);
    expect(screen.queryByText(/no events in this window yet/i)).not.toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getByText("2026-02-02")).toBeInTheDocument();
    expect(within(table).getByText("2026-02-09")).toBeInTheDocument();
  });

  it("shows a retryable error state (not the empty copy) when the query fails", () => {
    mockIsError = true;
    render(<LoadView />);
    // Distinct error UI, not the "No events in this window yet." empty state.
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/couldn't load resource data/i)).toBeInTheDocument();
    expect(screen.queryByText(/no events in this window yet/i)).not.toBeInTheDocument();
    // Retry button calls refetch.
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(mockRefetch).toHaveBeenCalledTimes(1);
  });

  it("exposes an accessible chart summary and an equivalent data table", () => {
    render(<LoadView />);
    // Chart container is a labelled image for assistive tech.
    const chart = screen.getByRole("img", { name: /resource load chart/i });
    expect(chart).toBeInTheDocument();
    // A table conveys the same per-period values.
    const table = screen.getByRole("table");
    expect(table).toBeInTheDocument();
    // Each period and its estimated value are present as text.
    expect(within(table).getByText("2026-02-02")).toBeInTheDocument();
    expect(within(table).getByText("2026-02-09")).toBeInTheDocument();
    expect(within(table).getByText("-3.0")).toBeInTheDocument();
    expect(within(table).getByText("5.0")).toBeInTheDocument();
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
    // "over budget" also appears as an accessible table column header when breaches exist.
    expect(screen.getByText(/weeks over budget/i)).toBeInTheDocument();
  });

  it("shows a non-color 'over budget' cue in the legend when breaches exist", () => {
    mockBuckets = [
      {
        period: "2026-02-02",
        totals: { time: "1.0", energy: "8", money: "0" },
        by_tag: null,
        breaches: [
          { period: "2026-02-02", resource_key: "energy", tag: "Family", limit: "3", actual: "8", overage: "5" },
        ],
      },
    ];
    mockBudgets = [
      { id: "b1", resource_key: "energy", granularity: "week", limit_amount: "3", tag_id: "t1" },
    ];
    render(<LoadView />);
    // A visible textual legend entry (⚠ + "over budget") conveys the breach
    // meaning without color, distinct from the "weeks over budget" totals label.
    const legendEntry = screen
      .getAllByText(/over budget/i)
      .find((el) => el.className === "legend-item");
    expect(legendEntry).toBeDefined();
    expect(legendEntry).toHaveTextContent("⚠");
  });

  it("labels the rolling window in the current granularity's units", () => {
    render(<LoadView />);
    // Selects, in order: resource, per, rolling, scale.
    const selects = screen.getAllByRole("combobox");
    // Turn rolling on (3) at the default weekly granularity.
    fireEvent.change(selects[2], { target: { value: "3" } });
    expect(screen.getByText(/rolling average over the last 3 weeks/i)).toBeInTheDocument();

    // Switching granularity to month re-labels the same window.
    fireEvent.change(selects[1], { target: { value: "month" } });
    expect(screen.getByText(/rolling average over the last 3 months/i)).toBeInTheDocument();
  });

  it("describes the rolling line as the same average in the hint, control and table", () => {
    // What the API returns: the average of each week and the 2 before it, with weeks
    // without events counted as zero (here: 0, 0, 6, then 3).
    mockBuckets = [
      {
        period: "2026-02-02",
        totals: { time: "1.0", energy: "6", money: "0" },
        occurrence_count: 1,
        rolling: { time: "0.3", energy: "2", money: "0" },
        by_tag: null,
      },
      {
        period: "2026-02-09",
        totals: { time: "0", energy: "0", money: "0" },
        occurrence_count: 0,
        rolling: { time: "0.3", energy: "2", money: "0" },
        by_tag: null,
      },
      {
        period: "2026-02-16",
        totals: { time: "1.0", energy: "3", money: "0" },
        occurrence_count: 1,
        rolling: { time: "0.7", energy: "3", money: "0" },
        by_tag: null,
      },
    ];
    render(<LoadView />);
    // Selects, in order: resource, per, rolling, scale.
    const rolling = screen.getAllByRole("combobox")[2];
    fireEvent.change(rolling, { target: { value: "3" } });

    expect(
      screen.getByText(
        "The line is the rolling average over the last 3 weeks; weeks without events count as zero."
      )
    ).toBeInTheDocument();
    expect(rolling).toHaveAttribute(
      "title",
      "Rolling average over the last N weeks; weeks without events count as zero."
    );
    // The screen-reader table names the column like the chart's legend and tooltip, and
    // lists the empty week too.
    const table = screen.getByRole("table");
    expect(
      within(table).getByRole("columnheader", { name: "rolling average (last 3 weeks)" })
    ).toBeInTheDocument();
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getAllByRole("cell").map((c) => c.textContent))).toEqual([
      ["6.0", "2.0"],
      ["0.0", "2.0"],
      ["3.0", "3.0"],
    ]);
  });

  it("fetches the shared window and shows which dates it covers", () => {
    render(
      <DateRangeProvider>
        <LoadView />
      </DateRangeProvider>
    );
    // With no provider override the default window is the current month, so the
    // panel both fetches it and labels it. The label reads the inclusive span.
    expect(lastStart).not.toBeNull();
    const start = new Date(lastStart!);
    expect(start.getDate()).toBe(1); // first of the month
    // The panel header shows the covered dates (e.g. "1 Oct – 31 Oct 2026").
    expect(
      screen.getByText((_t, el) => el?.className === "range-label")
    ).toHaveTextContent(/\d+ \w+ \u2013 \d+ \w+ \d{4}/);
  });
});
