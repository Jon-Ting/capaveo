"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { ResourceKey } from "./types";

export interface CalibrationStat {
  resource_key: ResourceKey;
  sample_count: number;
  total_estimated: string;
  total_actual: string;
  mean_signed_error: string;
  mean_pct_error: string | null;
}

export interface TagCalibration {
  tag: string;
  stats: CalibrationStat[];
}

export interface CalibrationReport {
  by_resource: CalibrationStat[];
  by_tag: TagCalibration[];
}

export function useCalibration(startISO?: string, endISO?: string) {
  const q = new URLSearchParams();
  if (startISO) q.set("start", startISO);
  if (endISO) q.set("end", endISO);
  const qs = q.toString();
  return useQuery<CalibrationReport>({
    queryKey: ["calibration", startISO ?? null, endISO ?? null],
    queryFn: () => api.get<CalibrationReport>(`/calibration${qs ? `?${qs}` : ""}`),
  });
}
