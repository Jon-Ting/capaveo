import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AuthForm } from "../components/AuthForm";
import { ApiError } from "../lib/api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

function fill(email: string, password: string) {
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: email } });
  fireEvent.change(screen.getByLabelText(/password/i), { target: { value: password } });
}

describe("AuthForm submit", () => {
  it("calls onSubmit with entered credentials", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={onSubmit} footer={null} />
    );
    fill("jon@example.com", "supersecret1");
    fireEvent.click(screen.getByRole("button", { name: /go/i }));
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith("jon@example.com", "supersecret1")
    );
  });

  it("shows the API error message on failure", async () => {
    const onSubmit = vi.fn().mockRejectedValue(new ApiError(401, "Invalid credentials"));
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={onSubmit} footer={null} />
    );
    fill("jon@example.com", "wrongpass");
    fireEvent.click(screen.getByRole("button", { name: /go/i }));
    expect(await screen.findByText(/invalid credentials/i)).toBeInTheDocument();
  });
});
