import { renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

const audUser = {
  id: "u1",
  email: "jon@example.com",
  timezone: "UTC",
  currency: "AUD",
  sustainable_weekly_energy: null,
};

vi.mock("../lib/api", () => ({
  api: { patch: vi.fn(async () => audUser) },
  ApiError: class ApiError extends Error {},
}));

import { api } from "../lib/api";
import { useUpdateCurrency } from "../lib/auth";
import { formatMoney, setMoneyCurrency } from "../lib/format";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

describe("useUpdateCurrency", () => {
  it("saves the currency, updates the session, re-points the formatter and marks data stale", async () => {
    setMoneyCurrency("USD");
    const qc = new QueryClient();
    qc.setQueryData(["session"], { ...audUser, currency: "USD" });
    qc.setQueryData(["aggregates", "2026-10-01", "2026-11-01", "week"], []);

    const { result } = renderHook(() => useUpdateCurrency(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync("AUD");

    expect(api.patch).toHaveBeenCalledWith("/auth/me", { currency: "AUD" });
    expect(qc.getQueryData(["session"])).toEqual(audUser);
    expect(qc.getQueryState(["session"])?.isInvalidated).toBe(false);
    expect(
      qc.getQueryState(["aggregates", "2026-10-01", "2026-11-01", "week"])?.isInvalidated
    ).toBe(true);
    // Money now renders in AUD (Intl shows "A$" for en-US + AUD).
    expect(formatMoney(5)).toContain("A$");
  });
});
