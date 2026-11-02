"use client";

import type { ReactNode } from "react";

import { AuthGuard } from "../AuthGuard";
import { NavBar } from "../NavBar";
import { DateRangeProvider } from "../../lib/dateRange";

// The chrome shared by every dashboard page (Calendar, Insights, Settings): the
// auth gate, the top nav, the shared date-range window, and the main landmark
// with the page's h1 (task 4.5). Each page supplies its own title and panels.
export function DashboardShell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <AuthGuard>
      <NavBar />
      <DateRangeProvider>
        <main className="container">
          <h1 className="sr-only">{title}</h1>
          {children}
        </main>
      </DateRangeProvider>
    </AuthGuard>
  );
}
