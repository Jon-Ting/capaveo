import { afterEach, describe, expect, it } from "vitest";

import {
  formatEnergy,
  formatHours,
  formatMoney,
  setMoneyCurrency,
  trimDecimal,
} from "../lib/format";

describe("formatMoney", () => {
  it("renders USD currency with symbol and 2 decimals", () => {
    expect(formatMoney(50)).toBe("$50.00");
    expect(formatMoney(15)).toBe("$15.00");
  });

  it("adds thousands separators", () => {
    expect(formatMoney(1234.5)).toBe("$1,234.50");
    expect(formatMoney(1000000)).toBe("$1,000,000.00");
  });

  it("rounds to 2 decimals", () => {
    expect(formatMoney(1.005)).toBe("$1.01");
    expect(formatMoney(2.994)).toBe("$2.99");
  });

  it("handles zero and negative", () => {
    expect(formatMoney(0)).toBe("$0.00");
    expect(formatMoney(-0)).toBe("$0.00"); // no "-$0.00"
    expect(formatMoney(-12.5)).toBe("-$12.50");
  });
});

describe("setMoneyCurrency", () => {
  // Leave the formatter back on USD so the other suites keep their $ assertions.
  afterEach(() => setMoneyCurrency("USD"));

  it("formats in the chosen currency", () => {
    setMoneyCurrency("EUR");
    expect(formatMoney(5)).toContain("€");
    setMoneyCurrency("AUD");
    expect(formatMoney(5)).toContain("A$");
  });

  it("shows the raw code for an unknown-but-valid currency", () => {
    setMoneyCurrency("ZZZ");
    expect(formatMoney(5)).toContain("ZZZ");
  });

  it("falls back to USD on a malformed code rather than throwing", () => {
    // Intl throws only on a wrong-length/non-letter code (it uppercases "aud" etc.).
    setMoneyCurrency("TOOLONG");
    expect(formatMoney(5)).toBe("$5.00");
  });
});

describe("formatEnergy", () => {
  it("renders one decimal, no sign by default", () => {
    expect(formatEnergy(8)).toBe("8.0");
    expect(formatEnergy(2)).toBe("2.0");
    expect(formatEnergy(-5)).toBe("-5.0");
    expect(formatEnergy(0)).toBe("0.0");
  });

  it("adds a leading + for positive when signed", () => {
    expect(formatEnergy(8, { signed: true })).toBe("+8.0");
    expect(formatEnergy(2, { signed: true })).toBe("+2.0");
  });

  it("keeps negatives as-is and never signs zero", () => {
    expect(formatEnergy(-5, { signed: true })).toBe("-5.0");
    expect(formatEnergy(0, { signed: true })).toBe("0.0");
    expect(formatEnergy(-0, { signed: true })).toBe("0.0");
  });

  it("adds thousands separators and rounds", () => {
    expect(formatEnergy(1234.56)).toBe("1,234.6");
    expect(formatEnergy(1234.56, { signed: true })).toBe("+1,234.6");
  });
});

describe("trimDecimal", () => {
  it("drops trailing zeros from a whole-number decimal", () => {
    expect(trimDecimal("2.00")).toBe("2");
    expect(trimDecimal("5.00")).toBe("5");
    expect(trimDecimal("-3.00")).toBe("-3");
  });

  it("keeps meaningful decimals", () => {
    expect(trimDecimal("5.50")).toBe("5.5");
    expect(trimDecimal("-2.25")).toBe("-2.25");
  });

  it("leaves empty and non-numeric strings untouched", () => {
    expect(trimDecimal("")).toBe("");
    expect(trimDecimal("  ")).toBe("  ");
    expect(trimDecimal("abc")).toBe("abc");
  });
});

describe("formatHours", () => {
  it("renders one decimal", () => {
    expect(formatHours(3.5)).toBe("3.5");
    expect(formatHours(0)).toBe("0.0");
    expect(formatHours(1234.5)).toBe("1,234.5");
  });

  it("appends a unit when requested", () => {
    expect(formatHours(3.5, { unit: true })).toBe("3.5 h");
  });
});
