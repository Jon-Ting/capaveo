import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const deleteMock = vi.fn().mockResolvedValue(undefined);
const updateMock = vi.fn().mockResolvedValue(undefined);
let budgetsData: unknown[] = [];

vi.mock("../lib/events", () => ({
  useTags: () => ({
    data: [
      {
        id: "t1",
        name: "Family",
        color: "#888888",
        kind: "people",
        default_energy: null,
        default_money: null,
      },
    ],
  }),
  useCreateTag: () => ({ mutateAsync: vi.fn() }),
  useUpdateTag: () => ({ mutateAsync: updateMock }),
  useDeleteTag: () => ({ mutateAsync: deleteMock, isPending: false }),
}));

vi.mock("../lib/budgets", () => ({
  useBudgets: () => ({ data: budgetsData }),
}));

import { TagManager } from "../components/TagManager";

describe("TagManager delete confirmation", () => {
  beforeEach(() => {
    deleteMock.mockClear();
    updateMock.mockClear();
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
    expect(
      screen.getByText(/1 budget scoped to this tag will be deleted too/i)
    ).toBeInTheDocument();
  });

  it("does not warn about budgets when none reference the tag", () => {
    budgetsData = [
      { id: "b2", resource_key: "energy", granularity: "week", limit_amount: "20", tag_id: null },
    ];
    render(<TagManager />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    expect(screen.queryByText(/will be deleted too/i)).not.toBeInTheDocument();
  });

  it("renames a tag inline, keeping its colour and kind", async () => {
    render(<TagManager />);
    fireEvent.click(screen.getByRole("button", { name: /rename/i }));
    const input = screen.getByRole("textbox", { name: /rename family/i });
    fireEvent.change(input, { target: { value: "Household" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await vi.waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({
        id: "t1",
        input: {
          name: "Household",
          color: "#888888",
          kind: "people",
          default_energy: null,
          default_money: null,
        },
      })
    );
  });

  it("changes a tag's colour via the colour picker", async () => {
    render(<TagManager />);
    const picker = screen.getByLabelText(/colour for family/i);
    fireEvent.change(picker, { target: { value: "#123456" } });
    await vi.waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({
        id: "t1",
        input: {
          name: "Family",
          color: "#123456",
          kind: "people",
          default_energy: null,
          default_money: null,
        },
      })
    );
  });

  it("sets a tag's default energy, keeping its other fields", async () => {
    render(<TagManager />);
    const input = screen.getByLabelText(/default energy for family/i);
    fireEvent.blur(input, { target: { value: "-2" } });
    await vi.waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({
        id: "t1",
        input: {
          name: "Family",
          color: "#888888",
          kind: "people",
          default_energy: "-2",
          default_money: null,
        },
      })
    );
  });

  it("clears a default when its field is emptied", async () => {
    render(<TagManager />);
    const input = screen.getByLabelText(/default money for family/i);
    fireEvent.blur(input, { target: { value: "" } });
    await vi.waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith({
        id: "t1",
        input: {
          name: "Family",
          color: "#888888",
          kind: "people",
          default_energy: null,
          default_money: null,
        },
      })
    );
  });
});
