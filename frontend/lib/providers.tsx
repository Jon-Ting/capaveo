"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { ErrorBoundary } from "../components/QueryState";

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
  return (
    <QueryClientProvider client={client}>
      <ErrorBoundary>{children}</ErrorBoundary>
    </QueryClientProvider>
  );
}
