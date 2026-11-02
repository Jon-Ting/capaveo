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

  it("shows a notice banner when one is passed", () => {
    render(
      <AuthForm
        title="Log in"
        submitLabel="Go"
        onSubmit={vi.fn()}
        footer={null}
        notice="Your session expired. Please log in again."
      />
    );
    expect(screen.getByRole("status")).toHaveTextContent(/your session expired/i);
  });

  it("renders no notice banner by default", () => {
    render(<AuthForm title="Log in" submitLabel="Go" onSubmit={vi.fn()} footer={null} />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("shows the API error message on failure", async () => {
    const onSubmit = vi.fn().mockRejectedValue(new ApiError(401, "Invalid credentials"));
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={onSubmit} footer={null} />
    );
    fill("jon@example.com", "wrongpass");
    fireEvent.click(screen.getByRole("button", { name: /go/i }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/invalid credentials/i);
  });

  it("clears the error once the user edits a field", async () => {
    const msg =
      "value is not a valid email address: The part after the @-sign is not valid. It should have a period.";
    const onSubmit = vi.fn().mockRejectedValue(new ApiError(422, msg));
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={onSubmit} footer={null} />
    );
    fill("review@localhost", "supersecret1");
    fireEvent.click(screen.getByRole("button", { name: /go/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(msg);
    fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "review@example.com" } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a busy label and aria-busy while the submission is pending", async () => {
    let resolve: () => void = () => {};
    const onSubmit = vi.fn(() => new Promise<void>((r) => (resolve = r)));
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={onSubmit} footer={null} />
    );
    fill("jon@example.com", "supersecret1");
    fireEvent.click(screen.getByRole("button", { name: /^go$/i }));
    // While pending: consistent "<verb>…" label + aria-busy.
    const busyBtn = await screen.findByRole("button", { name: /go…/i });
    expect(busyBtn).toHaveAttribute("aria-busy", "true");
    resolve();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^go$/i })).toHaveAttribute("aria-busy", "false")
    );
  });
});

describe("AuthForm autoComplete and autofocus", () => {
  it("uses login autoComplete values by default", () => {
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={vi.fn()} footer={null} />
    );
    expect(screen.getByLabelText(/email/i)).toHaveAttribute("autocomplete", "username");
    expect(screen.getByLabelText(/^password/i)).toHaveAttribute(
      "autocomplete",
      "current-password"
    );
  });

  it("uses register autoComplete values in register mode", () => {
    render(
      <AuthForm
        title="Create account"
        submitLabel="Register"
        mode="register"
        onSubmit={vi.fn()}
        footer={null}
      />
    );
    expect(screen.getByLabelText(/email/i)).toHaveAttribute("autocomplete", "username");
    expect(screen.getByLabelText(/^password/i)).toHaveAttribute(
      "autocomplete",
      "new-password"
    );
  });

  it("autofocuses the email field", () => {
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={vi.fn()} footer={null} />
    );
    expect(screen.getByLabelText(/email/i)).toHaveFocus();
  });
});

describe("AuthForm register mode", () => {
  it("shows the password requirement (min 8 characters)", () => {
    render(
      <AuthForm
        title="Create account"
        submitLabel="Register"
        mode="register"
        onSubmit={vi.fn()}
        footer={null}
      />
    );
    expect(screen.getByText(/at least 8 characters/i)).toBeInTheDocument();
    // Requirement is associated with the password field for assistive tech.
    const pwd = screen.getByLabelText(/^password/i);
    const describedBy = pwd.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy as string)).toHaveTextContent(
      /at least 8 characters/i
    );
  });

  it("does not show password requirements in login mode", () => {
    render(
      <AuthForm title="Log in" submitLabel="Go" onSubmit={vi.fn()} footer={null} />
    );
    expect(screen.queryByText(/at least 8 characters/i)).not.toBeInTheDocument();
  });

  it("blocks submit and announces an error when confirm-password does not match", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(
      <AuthForm
        title="Create account"
        submitLabel="Register"
        mode="register"
        onSubmit={onSubmit}
        footer={null}
      />
    );
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "jon@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: "supersecret1" },
    });
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: "different1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /register/i }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/do not match|don't match|match/i);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("submits when confirm-password matches", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(
      <AuthForm
        title="Create account"
        submitLabel="Register"
        mode="register"
        onSubmit={onSubmit}
        footer={null}
      />
    );
    fireEvent.change(screen.getByLabelText(/email/i), {
      target: { value: "jon@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: "supersecret1" },
    });
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: "supersecret1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /register/i }));
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith("jon@example.com", "supersecret1")
    );
  });
});
