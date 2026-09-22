"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { downloadFile } from "../lib/api";
import { useLogout, useSession } from "../lib/auth";

export function NavBar() {
  const { data: user } = useSession();
  const logout = useLogout();
  const router = useRouter();
  const [exporting, setExporting] = useState(false);

  const onLogout = async () => {
    await logout.mutateAsync();
    router.replace("/login");
  };

  const onExport = async () => {
    setExporting(true);
    try {
      await downloadFile("/events/export.csv", "events.csv");
    } finally {
      setExporting(false);
    }
  };

  return (
    <nav className="nav">
      <span className="nav-title">Capaveo</span>
      <div style={{ display: "flex", gap: "1rem", alignItems: "center" }}>
        {user && <span style={{ color: "var(--muted)", fontSize: "0.85rem" }}>{user.email}</span>}
        <button className="secondary" onClick={onExport} disabled={exporting}>
          {exporting ? "Exporting…" : "Export CSV"}
        </button>
        <button className="secondary" onClick={onLogout} disabled={logout.isPending}>
          Log out
        </button>
      </div>
    </nav>
  );
}
