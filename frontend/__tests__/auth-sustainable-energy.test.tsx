import { renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

const user = {
  id: "u1",
  email: "jon@example.com",
  timezone: "UTC",
  sustainable_weekly_energy: "12",
};

vi.mock("../lib/api", () => ({
  api: { patch: vi.fn(async () => user) },
  ApiError: class ApiError extends Error {},
}));

import { api } from "../lib/api";
import { useUpdateSustainableEnergy } from "../lib/auth";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useUpdateSustainableEnergy", () => {
  it("saves the level, updates the session and marks the forecast stale", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["session"], { ...user, sustainable_weekly_energy: null });
    qc.setQueryData(["forecast", "week", 8], {});

    const { result } = renderHook(() => useUpdateSustainableEnergy(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync("12");

    expect(api.patch).toHaveBeenCalledWith("/auth/me", { sustainable_weekly_energy: "12" });
    expect(qc.getQueryData(["session"])).toEqual(user);
    expect(qc.getQueryState(["forecast", "week", 8])?.isInvalidated).toBe(true);
  });

  it("sends null to clear the level", async () => {
    const qc = new QueryClient();
    const { result } = renderHook(() => useUpdateSustainableEnergy(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync(null);
    expect(api.patch).toHaveBeenCalledWith("/auth/me", { sustainable_weekly_energy: null });
  });
});
