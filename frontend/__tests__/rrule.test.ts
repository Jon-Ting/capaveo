import { describe, expect, it } from "vitest";

import { composeRrule, parseRrule, type Recurrence } from "../lib/rrule";

describe("composeRrule", () => {
  it("returns null when there is no recurrence", () => {
    expect(composeRrule(null)).toBeNull();
  });

  it("composes a bare FREQ when interval is 1 and end is never", () => {
    expect(composeRrule({ freq: "WEEKLY", interval: 1, end: { type: "never" } })).toBe(
      "FREQ=WEEKLY"
    );
  });

  it("includes INTERVAL only when greater than 1", () => {
    expect(composeRrule({ freq: "DAILY", interval: 3, end: { type: "never" } })).toBe(
      "FREQ=DAILY;INTERVAL=3"
    );
  });

  it("appends COUNT for an after-N end", () => {
    expect(composeRrule({ freq: "MONTHLY", interval: 1, end: { type: "count", count: 10 } })).toBe(
      "FREQ=MONTHLY;COUNT=10"
    );
  });

  it("appends a UTC UNTIL for an on-date end", () => {
    const rrule = composeRrule({
      freq: "WEEKLY",
      interval: 2,
      end: { type: "until", date: "2026-06-30" },
    });
    expect(rrule).toMatch(/^FREQ=WEEKLY;INTERVAL=2;UNTIL=\d{8}T\d{6}Z$/);
  });

  it("drops COUNT when count is not positive", () => {
    expect(composeRrule({ freq: "DAILY", interval: 1, end: { type: "count", count: 0 } })).toBe(
      "FREQ=DAILY"
    );
  });
});

describe("parseRrule", () => {
  it("returns null for empty/null input", () => {
    expect(parseRrule(null)).toBeNull();
    expect(parseRrule("")).toBeNull();
  });

  it("returns null when FREQ is missing or unsupported", () => {
    expect(parseRrule("INTERVAL=2")).toBeNull();
    expect(parseRrule("FREQ=HOURLY")).toBeNull();
  });

  it("parses a bare FREQ with defaults", () => {
    expect(parseRrule("FREQ=DAILY")).toEqual<Recurrence>({
      freq: "DAILY",
      interval: 1,
      end: { type: "never" },
    });
  });

  it("parses INTERVAL and COUNT", () => {
    expect(parseRrule("FREQ=WEEKLY;INTERVAL=2;COUNT=5")).toEqual<Recurrence>({
      freq: "WEEKLY",
      interval: 2,
      end: { type: "count", count: 5 },
    });
  });

  it("parses UNTIL back to a local calendar date", () => {
    const parsed = parseRrule("FREQ=DAILY;UNTIL=20260630T235959Z");
    expect(parsed?.end).toEqual({ type: "until", date: "2026-06-30" });
  });

  it("is case-insensitive on keys", () => {
    expect(parseRrule("freq=monthly;count=3")?.end).toEqual({ type: "count", count: 3 });
  });

  it("returns null for rules the editor can't represent, so they are kept verbatim", () => {
    // "Every weekday" and other parts outside FREQ/INTERVAL/COUNT/UNTIL.
    expect(parseRrule("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR")).toBeNull();
    expect(parseRrule("FREQ=MONTHLY;BYMONTHDAY=15")).toBeNull();
    expect(parseRrule("FREQ=WEEKLY;WKST=SU")).toBeNull();
  });
});

describe("round trip", () => {
  it("compose then parse preserves FREQ/INTERVAL/COUNT", () => {
    const rec: Recurrence = { freq: "WEEKLY", interval: 3, end: { type: "count", count: 12 } };
    expect(parseRrule(composeRrule(rec))).toEqual(rec);
  });

  it("compose then parse preserves an UNTIL date", () => {
    const rec: Recurrence = {
      freq: "MONTHLY",
      interval: 1,
      end: { type: "until", date: "2027-01-15" },
    };
    expect(parseRrule(composeRrule(rec))).toEqual(rec);
  });
});
