import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../lib/api";
import type { User } from "../lib/types";

const changePassword = { mutateAsync: vi.fn(), isPending: false };
const deleteAccount = { mutateAsync: vi.fn(), isPending: false };
const replace = vi.fn();
let user: User | null = null;

vi.mock("../lib/auth", () => ({
  useSession: () => ({ data: user }),
  useChangePassword: () => changePassword,
  useDeleteAccount: () => deleteAccount,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
}));

import { AccountPanel } from "../components/AccountPanel";

beforeEach(() => {
  changePassword.mutateAsync.mockReset().mockResolvedValue(undefined);
  deleteAccount.mutateAsync.mockReset().mockResolvedValue(undefined);
  replace.mockReset();
  user = {
    id: "u1",
    email: "jon@example.com",
    timezone: "UTC",
    currency: "USD",
    sustainable_weekly_energy: null,
  };
});

function typePassword(label: RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

describe("AccountPanel — change password", () => {
  it("submits the current and new password", async () => {
    render(<AccountPanel />);
    typePassword(/current password/i, "oldpass12");
    typePassword(/^new password/i, "brandnewpass9");
    typePassword(/confirm new password/i, "brandnewpass9");
    fireEvent.click(screen.getByRole("button", { name: /change password/i }));
    await waitFor(() =>
      expect(changePassword.mutateAsync).toHaveBeenCalledWith({
        current_password: "oldpass12",
        new_password: "brandnewpass9",
      })
    );
    expect(await screen.findByText(/password changed/i)).toBeInTheDocument();
  });

  it("blocks submit and shows an error when the new passwords differ", async () => {
    render(<AccountPanel />);
    typePassword(/current password/i, "oldpass12");
    typePassword(/^new password/i, "brandnewpass9");
    typePassword(/confirm new password/i, "different99");
    fireEvent.click(screen.getByRole("button", { name: /change password/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/don't match/i);
    expect(changePassword.mutateAsync).not.toHaveBeenCalled();
  });

  it("surfaces the backend error (e.g. wrong current password)", async () => {
    changePassword.mutateAsync.mockRejectedValue(new ApiError(400, "Current password is incorrect"));
    render(<AccountPanel />);
    typePassword(/current password/i, "wrong");
    typePassword(/^new password/i, "brandnewpass9");
    typePassword(/confirm new password/i, "brandnewpass9");
    fireEvent.click(screen.getByRole("button", { name: /change password/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/current password is incorrect/i);
  });
});

describe("AccountPanel — delete account", () => {
  it("deletes after password confirmation and redirects", async () => {
    render(<AccountPanel />);
    fireEvent.click(screen.getByRole("button", { name: /delete my account/i }));
    // The confirm dialog asks for the password.
    typePassword(/^password/i, "mypassword1");
    fireEvent.click(screen.getByRole("button", { name: /delete forever/i }));
    await waitFor(() => expect(deleteAccount.mutateAsync).toHaveBeenCalledWith("mypassword1"));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/register"));
  });

  it("shows the backend error and stays when the password is wrong", async () => {
    deleteAccount.mutateAsync.mockRejectedValue(new ApiError(400, "Password is incorrect"));
    render(<AccountPanel />);
    fireEvent.click(screen.getByRole("button", { name: /delete my account/i }));
    typePassword(/^password/i, "wrong");
    fireEvent.click(screen.getByRole("button", { name: /delete forever/i }));
    expect(await screen.findByText(/password is incorrect/i)).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it("cancels without deleting", () => {
    render(<AccountPanel />);
    fireEvent.click(screen.getByRole("button", { name: /delete my account/i }));
    fireEvent.click(screen.getByRole("button", { name: /^cancel$/i }));
    expect(screen.queryByRole("button", { name: /delete forever/i })).not.toBeInTheDocument();
    expect(deleteAccount.mutateAsync).not.toHaveBeenCalled();
  });
});
