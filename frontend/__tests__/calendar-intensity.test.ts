import { describe, expect, it } from "vitest";

import { localDateKey } from "../lib/datetime";
import { dayIntensityColors, intensityColor, swatchColor } from "../lib/intensity";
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
  // Day periods are local dates, so a cell must look up its own local date. Run
  // this under TZ=Australia/Sydney and TZ=America/Chicago too: in UTC the local
  // and UTC dates always agree.
  it("keys a calendar cell by its local date", () => {
    // Cells start at local midnight, which east of UTC is still the previous UTC date.
    expect(localDateKey(new Date(2026, 10, 4))).toBe("2026-11-04");
    // Late evening west of UTC is already the next UTC date.
    expect(localDateKey(new Date(2026, 10, 4, 23, 30))).toBe("2026-11-04");
    // Zero-padded, and the first of the year stays in its own year.
    expect(localDateKey(new Date(2027, 0, 1))).toBe("2027-01-01");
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

  it("paints legend swatches with the same color the grid renders", () => {
    // Zero/empty renders transparent in the grid, so the swatch must too (the
    // card background shows through, kept visible by the swatch border). It must
    // not substitute a different fill like #eee, which would mismatch the grid.
    const zero = intensityColor(0, 10, "energy");
    expect(zero).toBe("transparent");
    expect(swatchColor(zero)).toBe("transparent");

    // Non-zero stops are painted as-is.
    const tint = intensityColor(10, 10, "energy");
    expect(swatchColor(tint)).toBe(tint);
  });
});
