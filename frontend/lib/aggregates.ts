"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { AggregateBucket, ResourceKey } from "./types";

export type Granularity = "day" | "week" | "month" | "year";

export function useAggregates(
  startISO: string,
  endISO: string,
  granularity: Granularity,
  groupByTag = false,
  rollingWindow: number | null = null,
  includeBreaches = false
) {
  const q = new URLSearchParams({ start: startISO, end: endISO, granularity });
  if (groupByTag) q.set("group_by", "tag");
  if (rollingWindow != null) q.set("rolling_window", String(rollingWindow));
  if (includeBreaches) q.set("include_breaches", "true");
  return useQuery<AggregateBucket[]>({
    queryKey: [
      "aggregates",
      startISO,
      endISO,
      granularity,
      groupByTag,
      rollingWindow,
      includeBreaches,
    ],
    queryFn: () => api.get<AggregateBucket[]>(`/aggregates?${q.toString()}`),
    // Keep the previous window's buckets while the new window loads, so the
    // calendar's intensity tints don't flash empty as the user pages around.
    placeholderData: keepPreviousData,
  });
}

export const RESOURCE_LABELS: Record<ResourceKey, string> = {
  time: "Time (hours)",
  energy: "Energy",
  money: "Money",
};
