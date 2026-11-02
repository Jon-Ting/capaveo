import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import LoginPage from "../app/login/page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

vi.mock("../lib/auth", () => ({
  useLogin: () => ({ mutateAsync: vi.fn().mockResolvedValue(undefined) }),
}));

function setSearch(search: string) {
  Object.defineProperty(window, "location", {
    value: { ...window.location, search, pathname: "/login" },
    writable: true,
  });
}

afterEach(() => {
  setSearch("");
});

describe("LoginPage expired-session notice", () => {
  it("shows the expired-session notice when redirected with ?expired=1", () => {
    setSearch("?expired=1");
    render(<LoginPage />);
    expect(screen.getByRole("status")).toHaveTextContent(/your session expired/i);
  });

  it("shows no notice on a normal visit", () => {
    setSearch("");
    render(<LoginPage />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});
