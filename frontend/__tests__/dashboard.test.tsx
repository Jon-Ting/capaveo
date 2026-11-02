import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// The three dashboard pages (Calendar, Insights, Settings) share a DashboardShell
// (AuthGuard + NavBar + date-range provider + main landmark) and render
// dynamically-imported panels. Stub the shell and the panels so these tests focus
// on each page's landmark/heading structure (task 4.5).
vi.mock("../components/dashboard/DashboardShell", () => ({
  DashboardShell: ({ title, children }: { title: string; children: React.ReactNode }) => (
    <main>
      <h1 className="sr-only">{title}</h1>
      {children}
    </main>
  ),
}));

// Each panel is irrelevant to the landmark assertions; render nothing.
vi.mock("../components/dashboard/panels", () => ({
  CalendarView: () => null,
  ForecastSummaryPanel: () => null,
  LoadView: () => null,
  TagBreakdown: () => null,
  PeopleLoadPanel: () => null,
  CalibrationPanel: () => null,
  BudgetManager: () => null,
  TagManager: () => null,
  EventImport: () => null,
  ConnectionsManager: () => null,
  CurrencyControl: () => null,
  SustainableEnergyControl: () => null,
  AccountPanel: () => null,
}));

vi.mock("../components/dashboard/FirstRunGuide", () => ({
  FirstRunGuide: () => null,
}));

import CalendarPage from "../app/dashboard/page";
import InsightsPage from "../app/dashboard/insights/page";
import SettingsPage from "../app/dashboard/settings/page";

describe.each([
  ["Calendar", CalendarPage],
  ["Insights", InsightsPage],
  ["Settings", SettingsPage],
])("%s page", (title, Page) => {
  it("has exactly one h1 titled for the section and a main landmark", () => {
    render(<Page />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(title);
    expect(screen.getByRole("main")).toBeInTheDocument();
  });
});
