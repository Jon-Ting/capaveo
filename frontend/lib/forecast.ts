"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { ForecastGranularity, ForecastSummary } from "./types";

export function useForecastSummary(granularity: ForecastGranularity, periods: number) {
  const query = new URLSearchParams({ granularity, periods: String(periods) }).toString();
  return useQuery<ForecastSummary>({
    queryKey: ["forecast", granularity, periods],
    queryFn: () => api.get<ForecastSummary>(`/aggregates/forecast?${query}`),
  });
}
