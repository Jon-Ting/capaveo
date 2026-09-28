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
vi.mock("../lib/peopleLoad", () => ({
  usePeopleLoad: () => ({ data: mockReport, isLoading: mockLoading }),
}));

import { PeopleLoadPanel } from "../components/PeopleLoadPanel";

describe("PeopleLoadPanel", () => {
  it("shows an empty state when no people-category load exists", () => {
    mockReport = { rows: [] };
    mockLoading = false;
    render(<PeopleLoadPanel />);
    expect(screen.getByText(/no people-category load/i)).toBeInTheDocument();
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
});
