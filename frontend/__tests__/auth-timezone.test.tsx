import { renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

const sydneyUser = { id: "u1", email: "jon@example.com", timezone: "Australia/Sydney" };

vi.mock("../lib/api", () => ({
  api: { patch: vi.fn(async () => sydneyUser) },
  ApiError: class ApiError extends Error {},
}));

import { api } from "../lib/api";
import { useUpdateTimeZone } from "../lib/auth";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useUpdateTimeZone", () => {
  it("saves the zone, updates the session and marks zone-dependent data stale", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["session"], { ...sydneyUser, timezone: "UTC" });
    qc.setQueryData(["aggregates", "2026-10-01", "2026-11-01", "week"], []);
    qc.setQueryData(["forecast", "week", 8], {});

    const { result } = renderHook(() => useUpdateTimeZone(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync("Australia/Sydney");

    expect(api.patch).toHaveBeenCalledWith("/auth/me", { timezone: "Australia/Sydney" });
    expect(qc.getQueryData(["session"])).toEqual(sydneyUser);
    expect(qc.getQueryState(["session"])?.isInvalidated).toBe(false);
    expect(
      qc.getQueryState(["aggregates", "2026-10-01", "2026-11-01", "week"])?.isInvalidated
    ).toBe(true);
    expect(qc.getQueryState(["forecast", "week", 8])?.isInvalidated).toBe(true);
  });
});
