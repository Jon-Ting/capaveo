"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "./api";
import { setMoneyCurrency } from "./format";
import type { User } from "./types";

export const SESSION_KEY = ["session"] as const;

// The current user from /auth/me, which succeeds only with a valid cookie.
async function fetchSession(): Promise<User | null> {
  try {
    const user = await api.get<User>("/auth/me");
    // The single place every session load passes through, so point the money
    // formatter at the user's currency here rather than threading it everywhere.
    setMoneyCurrency(user.currency);
    return user;
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return null;
    throw err;
  }
}

// Session is derived from the server: /auth/me succeeds only with a valid cookie.
export function useSession() {
  return useQuery<User | null>({
    queryKey: SESSION_KEY,
    queryFn: fetchSession,
    retry: false,
    staleTime: 60_000,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (creds: { email: string; password: string }) =>
      api.post("/auth/login", creds),
    // Login sets the cookie but returns only a token, not the user. Fetch the
    // session now so the fresh user is cached before the caller navigates to the
    // dashboard; otherwise AuthGuard reads the stale null and bounces back to
    // login. fetchQuery (not refetchQueries) is required: after logout clears the
    // cache there is no session query to refetch, and the login page has no
    // observer to drive one.
    onSuccess: () => qc.fetchQuery({ queryKey: SESSION_KEY, queryFn: fetchSession }),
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
      qc.setQueryData(SESSION_KEY, user);
      // Days, weeks, budgets and the forecast follow the zone, and the first change can
      // re-anchor older events, so refetch everything else in the background.
      qc.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "session" });
    },
  });
}

export function useUpdateCurrency() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (currency: string) => api.patch<User>("/auth/me", { currency }),
    onSuccess: (user) => {
      setMoneyCurrency(user.currency);
      qc.setQueryData(SESSION_KEY, user);
      // Money is shown in every panel; refetch everything else so amounts re-render
      // in the new currency (the formatter is read at render time).
      qc.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "session" });
    },
  });
}

export function useUpdateSustainableEnergy() {
  const qc = useQueryClient();
  return useMutation({
    // `null` clears the target; a number sets it. The backend leaves other settings alone.
    mutationFn: (sustainable_weekly_energy: string | null) =>
      api.patch<User>("/auth/me", { sustainable_weekly_energy }),
    onSuccess: (user) => {
      qc.setQueryData(SESSION_KEY, user);
      // The forecast's energy anchor follows this target, so refresh it in the background.
      qc.invalidateQueries({ queryKey: ["forecast"] });
    },
  });
}

export function useChangePassword() {
  return useMutation({
    mutationFn: (body: { current_password: string; new_password: string }) =>
      api.post("/auth/change-password", body),
  });
}

export function useDeleteAccount() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (password: string) => api.post("/auth/delete-account", { password }),
    // The account and all its data are gone; empty the cache like logout so no
    // stale user data survives. The caller then redirects to a signed-out page.
    onSuccess: () => qc.clear(),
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
