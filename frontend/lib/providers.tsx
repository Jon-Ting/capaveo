"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

import { ErrorBoundary } from "../components/QueryState";
import { setUnauthorizedHandler } from "./api";

// The dashboard mounts ~10 data panels at once. With TanStack's defaults
// (staleTime: 0, refetchOnWindowFocus: true) every panel refetches on every tab
// refocus, producing stacked spinners and redundant traffic. A non-zero staleTime
// plus disabling focus refetch keeps a normal visit and refocus quiet. Individual
// queries (e.g. useSession) can still override staleTime as needed.
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
      },
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(createQueryClient);

  // A 401 on any data request means the cookie expired mid-session. Empty the
  // cache (per-user isolation) and send the user to login with a reason, instead
  // of leaving panels stuck on "Couldn't load…" with a Retry that can't succeed.
  // Skip if already on /login so the login page's own flows aren't disrupted.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      client.clear();
      if (!window.location.pathname.startsWith("/login")) {
        window.location.assign("/login?expired=1");
      }
    });
    return () => setUnauthorizedHandler(null);
  }, [client]);

  return (
    <QueryClientProvider client={client}>
      <ErrorBoundary>{children}</ErrorBoundary>
    </QueryClientProvider>
  );
}
