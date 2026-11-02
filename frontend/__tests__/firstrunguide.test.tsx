import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Occurrence } from "../lib/types";

const useOccurrences = vi.fn();
vi.mock("../lib/events", () => ({
  useOccurrences: (...a: unknown[]) => useOccurrences(...a),
}));

import { FirstRunGuide } from "../components/dashboard/FirstRunGuide";

function occ(): Occurrence {
  return {
    event_id: "e1",
    title: "Standup",
    start_at: "2026-11-02T09:00:00Z",
    end_at: "2026-11-02T09:30:00Z",
    all_day: false,
    duration_hours: 0.5,
    is_recurring: false,
    costs: [],
    tags: [],
  };
}

describe("FirstRunGuide", () => {
  beforeEach(() => useOccurrences.mockReset());

  it("shows the three-step checklist when the account has no events", () => {
    useOccurrences.mockReturnValue({ data: [], isLoading: false, isError: false });
    render(<FirstRunGuide />);
    expect(screen.getByRole("region", { name: /getting started/i })).toBeInTheDocument();
    expect(screen.getByText(/add some events/i)).toBeInTheDocument();
    expect(screen.getByText(/set their energy/i)).toBeInTheDocument();
    // The "set a budget" step links into Settings.
    expect(screen.getByRole("link", { name: /settings/i })).toHaveAttribute(
      "href",
      "/dashboard/settings"
    );
  });

  it("stays hidden once at least one event exists", () => {
    useOccurrences.mockReturnValue({ data: [occ()], isLoading: false, isError: false });
    const { container } = render(<FirstRunGuide />);
    expect(container).toBeEmptyDOMElement();
  });

  it("stays hidden while the first fetch is loading", () => {
    useOccurrences.mockReturnValue({ data: undefined, isLoading: true, isError: false });
    const { container } = render(<FirstRunGuide />);
    expect(container).toBeEmptyDOMElement();
  });

  it("stays hidden if the fetch errors (the calendar surfaces load errors)", () => {
    useOccurrences.mockReturnValue({ data: undefined, isLoading: false, isError: true });
    const { container } = render(<FirstRunGuide />);
    expect(container).toBeEmptyDOMElement();
  });
});
