import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

// Mock the api client so auth flows do not hit a real backend.
vi.mock("../lib/api", () => ({
  api: {
    post: vi.fn().mockResolvedValue(undefined),
    get: vi.fn(),
  },
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message?: string) {
      super(message);
      this.status = status;
    }
  },
}));

import { api } from "../lib/api";
import { useLogin, useLogout, useSession } from "../lib/auth";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useLogout onSuccess", () => {
  it("clears all cached user data on logout", async () => {
    const qc = new QueryClient();
    // Seed the cache with a previous user's session and personal/financial data.
    qc.setQueryData(["session"], { id: "u1", email: "jon@example.com" });
    qc.setQueryData(["events"], [{ id: "e1", title: "Private meeting" }]);
    qc.setQueryData(["budgets"], [{ id: "b1", amount: "5000.00" }]);
    qc.setQueryData(["people-load"], [{ tag: "family", energy: 12 }]);
    qc.setQueryData(["connections"], [{ id: "c1", provider: "google" }]);

    expect(qc.getQueryCache().getAll().length).toBeGreaterThan(0);

    const { result } = renderHook(() => useLogout(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync();

    await waitFor(() => expect(qc.getQueryCache().getAll()).toHaveLength(0));

    // No previously fetched user data remains in the cache.
    expect(qc.getQueryData(["events"])).toBeUndefined();
    expect(qc.getQueryData(["budgets"])).toBeUndefined();
    expect(qc.getQueryData(["people-load"])).toBeUndefined();
    expect(qc.getQueryData(["connections"])).toBeUndefined();
    expect(qc.getQueryData(["session"])).toBeUndefined();
  });
});

describe("log out then log back in", () => {
  it("populates the session before navigation, with one query client", async () => {
    const qc = new QueryClient();
    const nextUser = { id: "u2", email: "jon@example.com" };
    // /auth/me reflects whoever the cookie identifies: nobody after logout,
    // then the new user once login has set the cookie.
    let loggedIn = false;
    vi.mocked(api.get).mockImplementation(async () => (loggedIn ? nextUser : null));
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path === "/auth/login") loggedIn = true;
      return undefined;
    });

    // Seed and clear a previous session the way logout does.
    qc.setQueryData(["session"], { id: "u1", email: "old@example.com" });
    const logout = renderHook(() => useLogout(), { wrapper: wrapper(qc) });
    await logout.result.current.mutateAsync();

    // After logout the session query is no longer cached.
    expect(qc.getQueryData(["session"])).toBeUndefined();

    // Logging back in must leave the fresh user in ["session"] before the
    // caller navigates, so AuthGuard doesn't bounce back to /login.
    const login = renderHook(() => useLogin(), { wrapper: wrapper(qc) });
    await login.result.current.mutateAsync({ email: "jon@example.com", password: "pw" });

    expect(qc.getQueryData(["session"])).toEqual(nextUser);
  });

  it("useSession resolves to the user a fresh cookie identifies", async () => {
    const qc = new QueryClient();
    const user = { id: "u3", email: "sam@example.com" };
    vi.mocked(api.get).mockResolvedValue(user);

    const { result } = renderHook(() => useSession(), { wrapper: wrapper(qc) });
    await waitFor(() => expect(result.current.data).toEqual(user));
  });
});
