"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { useSession } from "../lib/auth";
import { Loading } from "./Loading";

// Client-side route guard: redirects to /login when there is no session.
export function AuthGuard({ children }: { children: ReactNode }) {
  const { data: user, isLoading } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && user === null) {
      router.replace("/login");
    }
  }, [isLoading, user, router]);

  if (isLoading)
    return (
      <div className="container">
        <Loading brand />
      </div>
    );
  if (!user) return null;
  return <>{children}</>;
}
