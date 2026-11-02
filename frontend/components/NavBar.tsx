"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { downloadFile } from "../lib/api";
import { useLogout, useSession } from "../lib/auth";
import { EventModal } from "./EventModal";
import { TimeZoneControl } from "./TimeZoneControl";

const SECTIONS = [
  { href: "/dashboard", label: "Calendar" },
  { href: "/dashboard/insights", label: "Insights" },
  { href: "/dashboard/settings", label: "Settings" },
] as const;

export function NavBar() {
  const { data: user } = useSession();
  const logout = useLogout();
  const router = useRouter();
  const pathname = usePathname();
  const [exporting, setExporting] = useState(false);
  const [newEventOpen, setNewEventOpen] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportDone, setExportDone] = useState(false);

  const onLogout = async () => {
    await logout.mutateAsync();
    router.replace("/login");
  };

  const onExport = async () => {
    setExporting(true);
    setExportError(null);
    setExportDone(false);
    try {
      await downloadFile("/events/export.csv", "events.csv");
      setExportDone(true);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Export failed";
      setExportError(`Export failed: ${message}`);
    } finally {
      setExporting(false);
    }
  };

  return (
    <nav className="nav">
      <div style={{ display: "flex", gap: "1rem", alignItems: "center", flexWrap: "wrap" }}>
        <Link href="/dashboard" className="nav-title">
          Capaveo
        </Link>
        <div className="nav-links">
          {SECTIONS.map((s) => {
            // Calendar ("/dashboard") is only active on an exact match; the deeper
            // sections match their own prefix.
            const active =
              s.href === "/dashboard" ? pathname === s.href : pathname?.startsWith(s.href);
            return (
              <Link
                key={s.href}
                href={s.href}
                className="nav-link"
                aria-current={active ? "page" : undefined}
              >
                {s.label}
              </Link>
            );
          })}
        </div>
      </div>
      <div style={{ display: "flex", gap: "1rem", alignItems: "center", flexWrap: "wrap" }}>
        {user && <span style={{ color: "var(--muted)", fontSize: "0.85rem" }}>{user.email}</span>}
        <TimeZoneControl />
        <button onClick={() => setNewEventOpen(true)}>New event</button>
        <button
          className="secondary"
          onClick={onExport}
          disabled={exporting}
          aria-busy={exporting}
        >
          {exporting ? "Exporting…" : "Export CSV"}
        </button>
        <button
          className="secondary"
          onClick={onLogout}
          disabled={logout.isPending}
          aria-busy={logout.isPending}
        >
          {logout.isPending ? "Logging out…" : "Log out"}
        </button>
        {exportError && (
          <span role="alert" style={{ color: "var(--danger)", fontSize: "0.85rem" }}>
            {exportError}
          </span>
        )}
        {exportDone && !exportError && (
          <span role="status" aria-live="polite" style={{ color: "var(--muted)", fontSize: "0.85rem" }}>
            Export ready
          </span>
        )}
      </div>
      {newEventOpen && (
        <EventModal eventId={null} onClose={() => setNewEventOpen(false)} />
      )}
    </nav>
  );
}
