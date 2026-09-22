import { describe, expect, it } from "vitest";

import { dateKey, dayIntensityColors } from "../lib/intensity";
import type { AggregateBucket } from "../lib/types";

function bucket(
  period: string,
  time: string,
  energy: string,
  money: string
): AggregateBucket {
  return { period, totals: { time, energy, money }, by_tag: null };
}

describe("calendar intensity", () => {
  it("uses the day period as the calendar lookup key", () => {
    expect(dateKey(new Date("2026-01-05T00:00:00Z"))).toBe("2026-01-05");
  });

  it("colors restorative and draining energy days against one max", () => {
    const colors = dayIntensityColors(
      [
        bucket("2026-01-05", "1", "-4", "0"),
        bucket("2026-01-06", "1", "8", "0"),
      ],
      "energy"
    );

    expect(colors.get("2026-01-05")).toContain("45, 160, 90");
    expect(colors.get("2026-01-06")).toContain("211, 51, 51");
  });

  it("uses the selected resource and leaves zero days transparent", () => {
    const colors = dayIntensityColors(
      [
        bucket("2026-01-05", "2", "0", "10"),
        bucket("2026-01-06", "0", "0", "0"),
      ],
      "money"
    );

    expect(colors.get("2026-01-05")).toContain("59, 110, 245");
    expect(colors.get("2026-01-06")).toBe("transparent");
  });
});
