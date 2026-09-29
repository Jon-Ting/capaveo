import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const createMock = vi.fn().mockResolvedValue({});
const deleteMock = vi.fn().mockResolvedValue(undefined);

vi.mock("../lib/budgets", () => ({
  useBudgets: () => ({
    data: [
      { id: "b1", resource_key: "energy", granularity: "week", limit_amount: "20", tag_id: null },
      { id: "b2", resource_key: "time", granularity: "month", limit_amount: "40", tag_id: "t1" },
    ],
  }),
  useCreateBudget: () => ({ mutateAsync: createMock }),
  useDeleteBudget: () => ({ mutateAsync: deleteMock }),
}));

vi.mock("../lib/events", () => ({
  useTags: () => ({ data: [{ id: "t1", name: "Family", color: "#888888", kind: "people" }] }),
}));

import { BudgetManager } from "../components/BudgetManager";

describe("BudgetManager", () => {
  it("lists existing budgets, resolving tag names", () => {
    render(<BudgetManager />);
    expect(screen.getByText("energy ≤ 20 / week")).toBeInTheDocument();
    // Tag-scoped budget shows the tag name, not the id.
    expect(screen.getByText("time ≤ 40 / month · Family")).toBeInTheDocument();
  });

  it("submits a new budget from the form", async () => {
    render(<BudgetManager />);
    fireEvent.change(screen.getByLabelText("Limit"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(createMock).toHaveBeenCalledWith(
      expect.objectContaining({ resource_key: "energy", granularity: "week", limit_amount: "15" })
    );
  });

  it("does not delete until the confirm dialog is confirmed", () => {
    render(<BudgetManager />);
    deleteMock.mockClear();
    fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    // Confirm dialog is shown; nothing deleted yet.
    expect(screen.getByRole("alertdialog", { name: /delete budget/i })).toBeInTheDocument();
    expect(deleteMock).not.toHaveBeenCalled();
    // Cancel aborts.
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(deleteMock).not.toHaveBeenCalled();
  });

  it("deletes a budget once confirmed", async () => {
    render(<BudgetManager />);
    deleteMock.mockClear();
    fireEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    fireEvent.click(screen.getByRole("button", { name: /delete budget/i }));
    await vi.waitFor(() => expect(deleteMock).toHaveBeenCalledWith("b1"));
  });
});
