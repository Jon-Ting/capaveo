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
vi.mock("../lib/calibration", () => ({
  useCalibration: () => ({ data: mockReport, isLoading: mockLoading }),
}));

import { CalibrationPanel } from "../components/CalibrationPanel";

describe("CalibrationPanel", () => {
  it("shows an empty state when there are no logged actuals", () => {
    mockReport = { by_resource: [], by_tag: [] };
    mockLoading = false;
    render(<CalibrationPanel />);
    expect(screen.getByText(/not enough data yet/i)).toBeInTheDocument();
  });

  it("renders per-resource bias with an over/under label", () => {
    mockReport = {
      by_resource: [
        {
          resource_key: "energy",
          sample_count: 3,
          total_estimated: "15",
          total_actual: "24",
          mean_signed_error: "3",
          mean_pct_error: "0.6",
        },
      ],
      by_tag: [
        {
          tag: "Family",
          stats: [
            {
              resource_key: "energy",
              sample_count: 2,
              total_estimated: "8",
              total_actual: "14",
              mean_signed_error: "3",
              mean_pct_error: "0.75",
            },
          ],
        },
      ],
    };
    mockLoading = false;
    render(<CalibrationPanel />);
    expect(screen.getByText("under-estimating")).toBeInTheDocument();
    expect(screen.getByText("+3.0")).toBeInTheDocument();
    expect(screen.getByText("60%")).toBeInTheDocument();
    // Per-tag chart heading appears when tag energy bias exists.
    expect(screen.getByText(/energy bias by tag/i)).toBeInTheDocument();
  });
});
