import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Loading } from "../components/Loading";

describe("Loading", () => {
  it("renders a polite status region with default wording", () => {
    render(<Loading />);
    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveTextContent("Loading…");
  });

  it("uses a custom label when provided", () => {
    render(<Loading label="Loading forecast…" />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading forecast…");
  });

  it("stays unbranded by default (no wordmark) for panel usage", () => {
    render(<Loading />);
    expect(screen.queryByText("Capaveo")).not.toBeInTheDocument();
  });

  it("shows the Capaveo wordmark above the spinner in branded mode", () => {
    render(<Loading brand />);
    expect(screen.getByText("Capaveo")).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeInTheDocument();
  });
});
