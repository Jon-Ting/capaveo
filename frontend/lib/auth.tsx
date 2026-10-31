"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "./api";
import type { User } from "./types";

// Session is derived from the server: /auth/me succeeds only with a valid cookie.
export function useSession() {
  return useQuery<User | null>({
    queryKey: ["session"],
    queryFn: async () => {
      try {
        return await api.get<User>("/auth/me");
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
    retry: false,
    staleTime: 60_000,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (creds: { email: string; password: string }) =>
      api.post("/auth/login", creds),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["session"] }),
  });
}

export function useRegister() {
  return useMutation({
    // `timezone` is the browser's zone; the backend uses UTC when it's missing.
    mutationFn: (creds: { email: string; password: string; timezone?: string }) =>
      api.post("/auth/register", creds),
  });
}

export function useUpdateTimeZone() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (timezone: string) => api.patch<User>("/auth/me", { timezone }),
    onSuccess: (user) => {
      qc.setQueryData(["session"], user);
      // Days, weeks, budgets and the forecast follow the zone, and the first change can
      // re-anchor older events, so refetch everything else in the background.
      qc.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "session" });
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/auth/logout"),
    // Empty the entire cache so no previous user's data (events, costs, budgets,
    // tags, people-load, connections) survives logout. Per-user isolation is a
    // non-negotiable product rule. The login screen then refetches a fresh session.
    onSuccess: () => qc.clear(),
  });
}
