"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { AggregateBucket, ResourceKey } from "./types";

export type Granularity = "day" | "week" | "month" | "year";

export function useAggregates(
  startISO: string,
  endISO: string,
  granularity: Granularity,
  groupByTag = false,
  rollingWindow: number | null = null
) {
  const q = new URLSearchParams({ start: startISO, end: endISO, granularity });
  if (groupByTag) q.set("group_by", "tag");
  if (rollingWindow != null) q.set("rolling_window", String(rollingWindow));
  return useQuery<AggregateBucket[]>({
    queryKey: ["aggregates", startISO, endISO, granularity, groupByTag, rollingWindow],
    queryFn: () => api.get<AggregateBucket[]>(`/aggregates?${q.toString()}`),
  });
}

export const RESOURCE_LABELS: Record<ResourceKey, string> = {
  time: "Time (hours)",
  energy: "Energy",
  money: "Money",
};
