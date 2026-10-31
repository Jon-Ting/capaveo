import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const register = { mutateAsync: vi.fn().mockResolvedValue({}) };
const login = { mutateAsync: vi.fn().mockResolvedValue({}) };
const replace = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("../lib/auth", () => ({ useRegister: () => register, useLogin: () => login }));

import RegisterPage from "../app/register/page";

describe("RegisterPage", () => {
  it("sends the browser's time zone with the new account", async () => {
    render(<RegisterPage />);
    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "jon@example.com" } });
    fireEvent.change(screen.getByLabelText(/^password/i), { target: { value: "supersecret1" } });
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: "supersecret1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /register/i }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(register.mutateAsync).toHaveBeenCalledWith({
      email: "jon@example.com",
      password: "supersecret1",
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    });
  });
});
