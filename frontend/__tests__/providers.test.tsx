import { describe, expect, it } from "vitest";

import { createQueryClient } from "../lib/providers";

describe("createQueryClient", () => {
  it("sets a non-zero staleTime and disables refetch on window focus", () => {
    const defaults = createQueryClient().getDefaultOptions().queries;
    expect(defaults?.staleTime).toBeGreaterThan(0);
    expect(defaults?.refetchOnWindowFocus).toBe(false);
  });
});
