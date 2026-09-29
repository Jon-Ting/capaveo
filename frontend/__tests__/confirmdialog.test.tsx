import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ConfirmDialog } from "../components/ConfirmDialog";

describe("ConfirmDialog", () => {
  it("renders as an alertdialog labelled by its title", () => {
    render(
      <ConfirmDialog title="Delete tag?" message="This cannot be undone." onConfirm={() => {}} onCancel={() => {}} />
    );
    expect(screen.getByRole("alertdialog", { name: /delete tag\?/i })).toBeInTheDocument();
  });

  it("autofocuses the confirm button", () => {
    render(<ConfirmDialog title="t" message="m" onConfirm={() => {}} onCancel={() => {}} />);
    expect(screen.getByRole("button", { name: /confirm/i })).toHaveFocus();
  });

  it("fires onConfirm only when confirm is clicked", () => {
    const onConfirm = vi.fn();
    render(<ConfirmDialog title="t" message="m" onConfirm={onConfirm} onCancel={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /confirm/i }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("fires onCancel on Cancel, Escape, and backdrop click", () => {
    const onCancel = vi.fn();
    render(<ConfirmDialog title="t" message="m" onConfirm={() => {}} onCancel={onCancel} />);
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    fireEvent.keyDown(screen.getByRole("alertdialog"), { key: "Escape" });
    fireEvent.click(screen.getByTestId("confirm-backdrop"));
    expect(onCancel).toHaveBeenCalledTimes(3);
  });
});
