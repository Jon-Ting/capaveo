import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

// Mock the api client so logout does not hit a real backend.
vi.mock("../lib/api", () => ({
  api: { post: vi.fn().mockResolvedValue(undefined) },
  ApiError: class ApiError extends Error {},
}));

import { useLogout } from "../lib/auth";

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
