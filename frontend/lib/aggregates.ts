"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { AggregateBucket, ResourceKey } from "./types";

export type Granularity = "day" | "week" | "month" | "year";

export function useAggregates(
  startISO: string,
  endISO: string,
  granularity: Granularity,
  groupByTag = false
) {
  const q = new URLSearchParams({ start: startISO, end: endISO, granularity });
  if (groupByTag) q.set("group_by", "tag");
  return useQuery<AggregateBucket[]>({
    queryKey: ["aggregates", startISO, endISO, granularity, groupByTag],
    queryFn: () => api.get<AggregateBucket[]>(`/aggregates?${q.toString()}`),
  });
}

export const RESOURCE_LABELS: Record<ResourceKey, string> = {
  time: "Time (hours)",
  energy: "Energy",
  money: "Money",
};
