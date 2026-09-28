"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type { CalendarConnection, SyncSummary } from "./types";

export function useConnections() {
  return useQuery<CalendarConnection[]>({
    queryKey: ["connections"],
    queryFn: () => api.get<CalendarConnection[]>("/sync/connections"),
  });
}

// Begin the Google OAuth flow: ask the backend for the consent URL, then hand
// the browser off to Google. The callback returns to the backend, which stores
// the connection; the user lands back on the dashboard afterwards.
export function useConnectGoogle() {
  return useMutation({
    mutationFn: () => api.post<{ authorization_url: string }>("/sync/google/connect"),
  });
}

export function useDisconnect() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.del<void>(`/sync/connections/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["connections"] }),
  });
}

export function useRunSync() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<SyncSummary>(`/sync/connections/${id}/sync`),
    onSuccess: () => {
      // A sync can create/update/delete events, so refresh everything derived.
      qc.invalidateQueries({ queryKey: ["occurrences"] });
      qc.invalidateQueries({ queryKey: ["aggregates"] });
      qc.invalidateQueries({ queryKey: ["forecast"] });
      qc.invalidateQueries({ queryKey: ["connections"] });
    },
  });
}
