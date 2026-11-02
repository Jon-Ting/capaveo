import { render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Capture the props passed to FullCalendar so we can assert which view and
// toolbar CalendarView chooses for the current screen width.
let fcProps: Record<string, unknown> | null = null;
vi.mock("@fullcalendar/react", () => ({
  default: (props: Record<string, unknown>) => {
    fcProps = props;
    return null;
  },
}));
vi.mock("@fullcalendar/daygrid", () => ({ default: {} }));
vi.mock("@fullcalendar/timegrid", () => ({ default: {} }));
vi.mock("@fullcalendar/multimonth", () => ({ default: {} }));
vi.mock("@fullcalendar/list", () => ({ default: {} }));
vi.mock("@fullcalendar/interaction", () => ({ default: {} }));

vi.mock("../lib/events", () => ({
  useOccurrences: () => ({ data: [], isLoading: false, isFetching: false }),
}));
vi.mock("../lib/aggregates", () => ({
  useAggregates: () => ({ data: [] }),
  RESOURCE_LABELS: { time: "Time (hours)", energy: "Energy", money: "Money" },
}));
vi.mock("../components/EventModal", () => ({ EventModal: () => null }));

import { CalendarView } from "../components/CalendarView";

// Stub matchMedia so the narrow-screen hook resolves deterministically.
function stubMatchMedia(matches: boolean) {
  window.matchMedia = vi.fn().mockReturnValue({
    matches,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }) as unknown as typeof window.matchMedia;
}

describe("CalendarView responsive view", () => {
  beforeEach(() => {
    fcProps = null;
  });
  afterEach(() => {
    // @ts-expect-error reset the stub between tests
    delete window.matchMedia;
  });

  it("uses the month grid and full toolbar on a wide screen", async () => {
    stubMatchMedia(false);
    render(<CalendarView />);
    await waitFor(() => expect(fcProps).not.toBeNull());
    expect(fcProps!.initialView).toBe("dayGridMonth");
    expect((fcProps!.headerToolbar as { right: string }).right).toContain("dayGridMonth");
    expect((fcProps!.headerToolbar as { right: string }).right).not.toContain("listMonth");
  });

  it("uses a readable list view and swaps the toolbar on a narrow screen", async () => {
    stubMatchMedia(true);
    render(<CalendarView />);
    await waitFor(() =>
      expect((fcProps!.headerToolbar as { right: string }).right).toContain("listMonth")
    );
    expect(fcProps!.initialView).toBe("listMonth");
    // The clip-prone grid month/year buttons are gone on a phone.
    expect((fcProps!.headerToolbar as { right: string }).right).not.toContain("dayGridMonth");
    expect((fcProps!.headerToolbar as { right: string }).right).not.toContain("multiMonthYear");
  });
});
