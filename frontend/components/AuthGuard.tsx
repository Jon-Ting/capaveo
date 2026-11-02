"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { useSession } from "../lib/auth";
import { Loading } from "./Loading";

// Client-side route guard: redirects to /login when there is no session.
export function AuthGuard({ children }: { children: ReactNode }) {
  const { data: user, isLoading, isFetching } = useSession();
  const router = useRouter();

  // A cached null (e.g. left over from logout) with a refetch in flight means a
  // login may be completing. Treat that as loading so we don't redirect before
  // the fresh session arrives.
  const resolving = isLoading || (user === null && isFetching);

  useEffect(() => {
    if (!resolving && user === null) {
      router.replace("/login");
    }
  }, [resolving, user, router]);

  if (resolving)
    return (
      <div className="container">
        <Loading brand />
      </div>
    );
  if (!user) return null;
  return <>{children}</>;
}
