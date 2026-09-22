"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useSession } from "../lib/auth";

export default function Home() {
  const { data: user, isLoading } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (isLoading) return;
    router.replace(user ? "/dashboard" : "/login");
  }, [isLoading, user, router]);

  return <div className="container">Loading…</div>;
}
