import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const deleteMock = vi.fn().mockResolvedValue(undefined);
let budgetsData: unknown[] = [];

vi.mock("../lib/events", () => ({
  useTags: () => ({
    data: [{ id: "t1", name: "Family", color: "#888888", kind: "people" }],
  }),
  useCreateTag: () => ({ mutateAsync: vi.fn() }),
  useUpdateTag: () => ({ mutateAsync: vi.fn() }),
  useDeleteTag: () => ({ mutateAsync: deleteMock, isPending: false }),
}));

vi.mock("../lib/budgets", () => ({
  useBudgets: () => ({ data: budgetsData }),
}));

import { TagManager } from "../components/TagManager";

describe("TagManager delete confirmation", () => {
  beforeEach(() => {
    deleteMock.mockClear();
    budgetsData = [];
  });

  it("does not delete until confirmed", () => {
    render(<TagManager />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    expect(screen.getByRole("alertdialog", { name: /delete tag/i })).toBeInTheDocument();
    expect(deleteMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(deleteMock).not.toHaveBeenCalled();
  });

  it("deletes once confirmed", async () => {
    render(<TagManager />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    fireEvent.click(screen.getByRole("button", { name: /delete tag/i }));
    await vi.waitFor(() => expect(deleteMock).toHaveBeenCalledWith("t1"));
  });

  it("warns when a budget references the tag", () => {
    budgetsData = [
      { id: "b1", resource_key: "energy", granularity: "week", limit_amount: "20", tag_id: "t1" },
    ];
    render(<TagManager />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    expect(screen.getByText(/1 budget scoped to this tag will be orphaned/i)).toBeInTheDocument();
  });

  it("does not warn about budgets when none reference the tag", () => {
    budgetsData = [
      { id: "b2", resource_key: "energy", granularity: "week", limit_amount: "20", tag_id: null },
    ];
    render(<TagManager />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    expect(screen.queryByText(/will be orphaned/i)).not.toBeInTheDocument();
  });
});
