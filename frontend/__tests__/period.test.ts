import { describe, expect, it } from "vitest";

import { formatPeriod } from "../lib/period";

describe("formatPeriod", () => {
  it("formats day keys as 'Mon D'", () => {
    expect(formatPeriod("2026-02-09", "day")).toBe("Feb 9");
    expect(formatPeriod("2026-12-01", "day")).toBe("Dec 1");
    expect(formatPeriod("2026-01-31", "day")).toBe("Jan 31");
  });

  it("formats week keys as 'wk of Mon D' (Monday of the week)", () => {
    expect(formatPeriod("2026-02-09", "week")).toBe("wk of Feb 9");
    expect(formatPeriod("2026-02-02", "week")).toBe("wk of Feb 2");
  });

  it("formats month keys as 'Mon YYYY'", () => {
    expect(formatPeriod("2026-02", "month")).toBe("Feb 2026");
    expect(formatPeriod("2026-12", "month")).toBe("Dec 2026");
  });

  it("returns year keys unchanged", () => {
    expect(formatPeriod("2026", "year")).toBe("2026");
  });

  it("does not shift the day across timezones (no Date parsing)", () => {
    // A UTC-midnight parse in a negative-offset zone would roll back a day;
    // string parsing keeps the calendar day intact.
    expect(formatPeriod("2026-03-01", "day")).toBe("Mar 1");
  });

  it("returns unrecognized keys unchanged (defensive)", () => {
    expect(formatPeriod("garbage", "day")).toBe("garbage");
    expect(formatPeriod("2026-13-40", "day")).toBe("2026-13-40");
    expect(formatPeriod("2026-99", "month")).toBe("2026-99");
    expect(formatPeriod("", "day")).toBe("");
  });
});
