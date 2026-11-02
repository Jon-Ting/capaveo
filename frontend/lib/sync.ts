"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import { invalidateEventData } from "./events";
import type { CalendarConnection, SyncConfig, SyncSummary } from "./types";

export function useConnections() {
  return useQuery<CalendarConnection[]>({
    queryKey: ["connections"],
    queryFn: () => api.get<CalendarConnection[]>("/sync/connections"),
  });
}

// Whether a Google OAuth client is configured on the backend. Lets the UI hide the
// connect button when it isn't, so the user never reaches Google's "missing client_id"
// error. Rarely changes, so cache it for the session.
export function useSyncConfig() {
  return useQuery<SyncConfig>({
    queryKey: ["sync-config"],
    queryFn: () => api.get<SyncConfig>("/sync/config"),
    staleTime: Infinity,
  });
}

// Begin the Google OAuth flow: ask the backend for the consent URL, then hand
// the browser off to Google. The callback returns to the backend, which stores
// the connection; the user lands back on the dashboard afterwards.
export function useConnectGoogle() {
  // `pushExisting` opts in to copying the user's existing events to Google on first
  // connect. Default false: a connect only imports.
  return useMutation<{ authorization_url: string }, Error, boolean>({
    mutationFn: (pushExisting) =>
      api.post<{ authorization_url: string }>("/sync/google/connect", {
        push_existing: pushExisting,
      }),
  });
}

export function useDisconnect() {
  const qc = useQueryClient();
  return useMutation({
    // `removeEvents` deletes the events imported through this connection; the default
    // keeps them (and their Google links) so a reconnect re-links instead of duplicating.
    mutationFn: ({ id, removeEvents = false }: { id: string; removeEvents?: boolean }) =>
      api.del<void>(`/sync/connections/${id}?remove_events=${removeEvents}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["connections"] }),
  });
}

export function useRunSync() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.post<SyncSummary>(`/sync/connections/${id}/sync`),
    onSuccess: () => {
      // A sync can create/update/delete events and tags, so refresh every derived panel.
      invalidateEventData(qc);
      qc.invalidateQueries({ queryKey: ["connections"] });
    },
  });
}
