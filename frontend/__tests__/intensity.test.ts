import { describe, expect, it } from "vitest";

import {
  amountFor,
  dateKey,
  intensityColor,
  legendStops,
  maxAbs,
  scalingAnchor,
} from "../lib/intensity";
import type { AggregateBucket } from "../lib/types";

function bucket(time: string, energy: string, money: string): AggregateBucket {
  return { period: "p", totals: { time, energy, money }, by_tag: null };
}

describe("intensity", () => {
  it("amountFor reads the numeric total", () => {
    expect(amountFor(bucket("2.5", "-3", "40"), "energy")).toBe(-3);
    expect(amountFor(bucket("2.5", "-3", "40"), "time")).toBe(2.5);
  });

  it("maxAbs uses absolute magnitude (handles negative energy)", () => {
    const b = [bucket("0", "-8", "0"), bucket("0", "3", "0")];
    expect(maxAbs(b, "energy")).toBe(8);
  });

  it("zero or no-max yields transparent", () => {
    expect(intensityColor(0, 10, "energy")).toBe("transparent");
    expect(intensityColor(5, 0, "time")).toBe("transparent");
  });

  it("energy uses diverging colors: green restorative, red draining", () => {
    expect(intensityColor(-5, 10, "energy")).toContain("45, 160, 90");
    expect(intensityColor(5, 10, "energy")).toContain("211, 51, 51");
  });

  it("time/money use sequential blue", () => {
    expect(intensityColor(5, 10, "time")).toContain("59, 110, 245");
    expect(intensityColor(5, 10, "money")).toContain("59, 110, 245");
  });

  it("higher magnitude -> higher alpha", () => {
    const low = intensityColor(2, 10, "time");
    const high = intensityColor(10, 10, "time");
    const alpha = (s: string) => Number(s.match(/, ([\d.]+)\)$/)![1]);
    expect(alpha(high)).toBeGreaterThan(alpha(low));
  });

  it("legend for energy shows restorative and draining ends", () => {
    const stops = legendStops(8, "energy");
    expect(stops.map((s) => s.label).join(" ")).toMatch(/restorative/);
    expect(stops.map((s) => s.label).join(" ")).toMatch(/draining/);
  });
});

describe("dateKey (UTC-day attribution)", () => {
  // Locks the known limitation: day attribution is by UTC calendar day, not the
  // user's local day. A late-night local event stored as UTC ISO can key to the
  // adjacent UTC day. See lib/intensity.ts dateKey doc + backend bucket_key.
  it("keys by the UTC calendar day of the timestamp", () => {
    expect(dateKey(new Date("2024-03-15T12:00:00Z"))).toBe("2024-03-15");
  });

  it("a late-night event west of UTC lands on the next UTC day", () => {
    // 23:30 on Mar 15 at UTC-05:00 is 04:30 Mar 16 UTC -> attributed to Mar 16.
    expect(dateKey(new Date("2024-03-16T04:30:00Z"))).toBe("2024-03-16");
  });

  it("an early-morning event east of UTC lands on the previous UTC day", () => {
    // 01:00 on Mar 16 at UTC+09:00 is 16:00 Mar 15 UTC -> attributed to Mar 15.
    expect(dateKey(new Date("2024-03-15T16:00:00Z"))).toBe("2024-03-15");
  });
});

describe("scalingAnchor", () => {
  const rows = [bucket("0", "4", "0"), bucket("0", "10", "0")];

  it("relative mode uses the view max magnitude (unchanged default)", () => {
    expect(scalingAnchor(rows, "energy", "relative", 20)).toBe(10);
    expect(scalingAnchor(rows, "energy", "relative", null)).toBe(10);
  });

  it("absolute mode anchors to the budget limit", () => {
    expect(scalingAnchor(rows, "energy", "absolute", 20)).toBe(20);
  });

  it("absolute mode falls back to view max when no budget exists (no error)", () => {
    expect(scalingAnchor(rows, "energy", "absolute", null)).toBe(10);
    expect(scalingAnchor(rows, "energy", "absolute", 0)).toBe(10);
  });
});
