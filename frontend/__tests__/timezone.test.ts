import { afterEach, describe, expect, it, vi } from "vitest";

import { browserTimeZone, timeZoneOptions, zoneLabel } from "../lib/timezone";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("browserTimeZone", () => {
  it("returns the zone the browser reports", () => {
    expect(browserTimeZone()).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
  });
});

describe("timeZoneOptions", () => {
  it("lists zones once each, sorted, with UTC and the extra zones", () => {
    const zones = timeZoneOptions(["Australia/Sydney", "Australia/Sydney", null, undefined]);
    expect(zones).toEqual(expect.arrayContaining(["UTC", "Australia/Sydney", "America/Chicago"]));
    expect(new Set(zones).size).toBe(zones.length);
    expect([...zones].sort()).toEqual(zones);
  });

  it("still offers UTC and the extra zones when the browser can't list zones", () => {
    vi.spyOn(Intl, "supportedValuesOf").mockImplementation(() => {
      throw new TypeError("not supported");
    });
    expect(timeZoneOptions(["Australia/Sydney"])).toEqual(["Australia/Sydney", "UTC"]);
  });
});

describe("zoneLabel", () => {
  it("shows underscores as spaces", () => {
    expect(zoneLabel("America/New_York")).toBe("America/New York");
  });
});
