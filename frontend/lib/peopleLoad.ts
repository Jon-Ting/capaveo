"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";

export interface PeopleLoadRow {
  tag: string;
  color: string;
  time: string;
  energy: string;
  money: string;
  occurrences: number;
}

export interface PeopleLoadReport {
  rows: PeopleLoadRow[];
}

// Which people-categories cost the most over [start, end]. Energy is signed.
export function usePeopleLoad(startISO: string, endISO: string) {
  const qs = new URLSearchParams({ start: startISO, end: endISO }).toString();
  return useQuery<PeopleLoadReport>({
    queryKey: ["people-load", startISO, endISO],
    queryFn: () => api.get<PeopleLoadReport>(`/aggregates/people-load?${qs}`),
  });
}
