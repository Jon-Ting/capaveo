import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// The dashboard composes an AuthGuard, NavBar, a date-range provider and ten
// dynamically-imported panels. Stub them all so this test focuses purely on the
// page's landmark/heading structure (task AX4).
vi.mock("../components/AuthGuard", () => ({
  AuthGuard: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));
vi.mock("../components/NavBar", () => ({ NavBar: () => <nav /> }));
vi.mock("../lib/dateRange", () => ({
  DateRangeProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

// next/dynamic returns a component that renders nothing here; each panel is
// irrelevant to the landmark assertions.
vi.mock("next/dynamic", () => ({ default: () => () => null }));

import DashboardPage from "../app/dashboard/page";

describe("DashboardPage", () => {
  it("has exactly one h1 and a main landmark", () => {
    render(<DashboardPage />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/capaveo dashboard/i);
    expect(screen.getByRole("main")).toBeInTheDocument();
  });
});
