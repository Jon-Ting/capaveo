import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PanelBoundary } from "../components/QueryState";

// React logs a console.error when an error boundary catches. Silence it so the
// test output stays readable; the assertions prove containment either way.
beforeEach(() => vi.spyOn(console, "error").mockImplementation(() => {}));
afterEach(() => vi.restoreAllMocks());

function Boom(): ReactNode {
  throw new Error("chunk load failed");
}

describe("PanelBoundary", () => {
  it("contains a throwing panel without taking down its siblings", () => {
    render(
      <>
        <PanelBoundary label="the calendar">
          <Boom />
        </PanelBoundary>
        <PanelBoundary label="budgets">
          <p>budgets content</p>
        </PanelBoundary>
      </>
    );

    expect(screen.getByRole("alert")).toHaveTextContent(/couldn't load the calendar/i);
    expect(screen.getByText("budgets content")).toBeInTheDocument();
  });

  it("retries by remounting the child so a transient failure can recover", () => {
    let shouldThrow = true;
    function Flaky(): ReactNode {
      if (shouldThrow) throw new Error("chunk load failed");
      return <p>recovered</p>;
    }

    render(
      <PanelBoundary label="the calendar">
        <Flaky />
      </PanelBoundary>
    );

    expect(screen.getByRole("alert")).toBeInTheDocument();

    // The next render will succeed, so clicking "Try again" should remount and recover.
    shouldThrow = false;
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));

    expect(screen.getByText("recovered")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("falls back to generic wording when no label is given", () => {
    render(
      <PanelBoundary>
        <Boom />
      </PanelBoundary>
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/couldn't load this panel/i);
  });
});
