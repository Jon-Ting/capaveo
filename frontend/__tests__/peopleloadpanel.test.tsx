import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// Recharts' ResponsiveContainer needs a size; stub it to a fixed box.
vi.mock("recharts", async () => {
  const actual = await vi.importActual<typeof import("recharts")>("recharts");
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 600, height: 220 }}>{children}</div>
    ),
  };
});

let mockReport: unknown = null;
let mockLoading = false;
let mockIsError = false;
const mockRefetch = vi.fn();
vi.mock("../lib/peopleLoad", () => ({
  usePeopleLoad: () => ({
    data: mockReport,
    isLoading: mockLoading,
    isError: mockIsError,
    refetch: mockRefetch,
  }),
}));

import { fireEvent } from "@testing-library/react";
import { beforeEach } from "vitest";

import { energyColor, PeopleLoadPanel } from "../components/PeopleLoadPanel";

describe("PeopleLoadPanel", () => {
  beforeEach(() => {
    mockReport = null;
    mockLoading = false;
    mockIsError = false;
    mockRefetch.mockClear();
  });

  it("shows an empty state when no people-category load exists", () => {
    mockReport = { rows: [] };
    mockLoading = false;
    render(<PeopleLoadPanel />);
    expect(screen.getByText(/no people-category load/i)).toBeInTheDocument();
  });

  it("shows a retryable error state (not the empty copy) when the query fails", () => {
    mockIsError = true;
    render(<PeopleLoadPanel />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/couldn't load people-category load/i)).toBeInTheDocument();
    expect(screen.queryByText(/no people-category load in this window/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(mockRefetch).toHaveBeenCalledTimes(1);
  });

  it("ranks people tags with signed energy and per-row detail", () => {
    mockReport = {
      rows: [
        { tag: "Family", color: "#d33", time: "6", energy: "8", money: "0", occurrences: 3 },
        { tag: "Partner", color: "#2da05a", time: "4", energy: "-5", money: "20", occurrences: 2 },
      ],
    };
    mockLoading = false;
    render(<PeopleLoadPanel />);

    expect(screen.getByText("Family")).toBeInTheDocument();
    expect(screen.getByText("Partner")).toBeInTheDocument();
    // Positive energy shows a leading "+"; restorative shows the negative value.
    expect(screen.getByText("+8.0")).toBeInTheDocument();
    expect(screen.getByText("-5.0")).toBeInTheDocument();
    // Occurrence count is surfaced.
    expect(screen.getByText("3")).toBeInTheDocument();
  });

  it("frames itself as the people-category slice of the tag breakdown", () => {
    mockReport = {
      rows: [
        { tag: "Family", color: "#d33", time: "6", energy: "8", money: "0", occurrences: 3 },
      ],
    };
    render(<PeopleLoadPanel />);
    expect(screen.getByText(/people-category slice of/i)).toBeInTheDocument();
    expect(screen.getByText(/load by tag/i)).toBeInTheDocument();
  });

  it("colours bars by draining (orange) vs restorative (green), not tag colour", () => {
    // Direction is encoded by energy sign, independent of the tag's own colour.
    expect(energyColor(8)).toBe("#c66a1f"); // draining (positive)
    expect(energyColor(-5)).toBe("#2da05a"); // restorative (negative)
    expect(energyColor(0)).toBe("#c66a1f"); // zero/neutral reads as draining
  });

  it("associates the chart with the data table for assistive tech", () => {
    mockReport = {
      rows: [
        { tag: "Family", color: "#d33", time: "6", energy: "8", money: "0", occurrences: 3 },
      ],
    };
    render(<PeopleLoadPanel />);
    const chart = screen.getByRole("img", { name: /people-category energy load/i });
    expect(chart).toHaveAttribute("aria-describedby", "people-load-table");
    expect(document.getElementById("people-load-table")).toBeInTheDocument();
  });
});
