import { renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi, beforeEach } from "vitest";
import type { ReactNode } from "react";

// Mock the api client so mutations resolve without a backend.
vi.mock("../lib/api", () => ({
  api: {
    post: vi.fn().mockResolvedValue({}),
    put: vi.fn().mockResolvedValue({}),
    del: vi.fn().mockResolvedValue(undefined),
    get: vi.fn().mockResolvedValue([]),
  },
  uploadFile: vi.fn().mockResolvedValue({ imported: 0, skipped: 0, errors: [] }),
}));

import {
  useCreateEvent,
  useSetOccurrenceActuals,
  useImportEvents,
  useUpdateTag,
} from "../lib/events";
import { useRunSync } from "../lib/sync";

function wrapper(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}

// Collect the first element of every invalidated query key across one mutation.
function trackInvalidations(qc: QueryClient): string[] {
  const keys: string[] = [];
  vi.spyOn(qc, "invalidateQueries").mockImplementation((filters?: { queryKey?: unknown }) => {
    const key = filters?.queryKey;
    if (Array.isArray(key) && typeof key[0] === "string") keys.push(key[0]);
    return Promise.resolve();
  });
  return keys;
}

// The panels every event/tag mutation must refresh. people-load and calibration
// are the two the review flagged as going stale; the rest guard against regressions.
const DEPENDENT_KEYS = [
  "occurrences",
  "aggregates",
  "forecast",
  "tags",
  "people-load",
  "calibration",
  "occurrence-actuals",
];

describe("shared dependent-data invalidation", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("event create invalidates people-load and calibration", async () => {
    const qc = new QueryClient();
    const keys = trackInvalidations(qc);
    const { result } = renderHook(() => useCreateEvent(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync({
      title: "x",
      start_at: "2026-01-05T09:00:00Z",
      end_at: "2026-01-05T10:00:00Z",
      costs: [],
      tag_ids: [],
    });
    expect(keys).toEqual(expect.arrayContaining(["people-load", "calibration"]));
    expect(keys).toEqual(expect.arrayContaining(DEPENDENT_KEYS));
  });

  it("tag update invalidates people-load and calibration", async () => {
    const qc = new QueryClient();
    const keys = trackInvalidations(qc);
    const { result } = renderHook(() => useUpdateTag(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync({ id: "t1", input: { name: "family", kind: "people" } });
    expect(keys).toEqual(expect.arrayContaining(["people-load", "calibration"]));
  });

  it("logging an actual invalidates people-load and calibration", async () => {
    const qc = new QueryClient();
    const keys = trackInvalidations(qc);
    const { result } = renderHook(() => useSetOccurrenceActuals(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync({
      id: "e1",
      occurrenceStart: "2026-01-05T09:00:00Z",
      actuals: [{ resource_key: "energy", actual_amount: "4" }],
    });
    expect(keys).toEqual(expect.arrayContaining(["people-load", "calibration"]));
  });

  it("CSV import invalidates people-load and calibration", async () => {
    const qc = new QueryClient();
    const keys = trackInvalidations(qc);
    const { result } = renderHook(() => useImportEvents(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync(new File(["title\nx"], "e.csv", { type: "text/csv" }));
    expect(keys).toEqual(expect.arrayContaining(["people-load", "calibration"]));
  });

  it("a sync invalidates people-load, calibration and connections", async () => {
    const qc = new QueryClient();
    const keys = trackInvalidations(qc);
    const { result } = renderHook(() => useRunSync(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync("c1");
    expect(keys).toEqual(expect.arrayContaining(["people-load", "calibration", "connections"]));
  });

  it("never invalidates the session query", async () => {
    const qc = new QueryClient();
    const keys = trackInvalidations(qc);
    const { result } = renderHook(() => useCreateEvent(), { wrapper: wrapper(qc) });
    await result.current.mutateAsync({
      title: "x",
      start_at: "2026-01-05T09:00:00Z",
      end_at: "2026-01-05T10:00:00Z",
      costs: [],
      tag_ids: [],
    });
    expect(keys).not.toContain("session");
  });
});
