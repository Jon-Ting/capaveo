"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useConnectGoogle, useConnections, useDisconnect, useRunSync } from "../lib/sync";
import type { CalendarConnection, SyncSummary } from "../lib/types";

function summarize(s: SyncSummary): string {
  const dir = (d: SyncSummary["inbound"]) =>
    `+${d.created} ~${d.updated} -${d.deleted}` + (d.skipped ? ` (${d.skipped} skipped)` : "");
  return `In: ${dir(s.inbound)} · Out: ${dir(s.outbound)}`;
}

export function ConnectionsManager() {
  const { data: connections } = useConnections();
  const connectGoogle = useConnectGoogle();
  const disconnect = useDisconnect();
  const runSync = useRunSync();

  const [error, setError] = useState<string | null>(null);
  const [summaries, setSummaries] = useState<Record<string, SyncSummary>>({});
  const [syncingId, setSyncingId] = useState<string | null>(null);

  const onConnect = async () => {
    setError(null);
    try {
      const { authorization_url } = await connectGoogle.mutateAsync();
      // Hand off to Google's consent screen.
      window.location.assign(authorization_url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start Google connect");
    }
  };

  const onSync = async (id: string) => {
    setError(null);
    setSyncingId(id);
    try {
      const summary = await runSync.mutateAsync(id);
      setSummaries((prev) => ({ ...prev, [id]: summary }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sync failed");
    } finally {
      setSyncingId(null);
    }
  };

  const onDisconnect = async (id: string) => {
    setError(null);
    try {
      await disconnect.mutateAsync(id);
      setSummaries((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not disconnect");
    }
  };

  const lastSynced = (c: CalendarConnection) =>
    c.last_synced_at ? new Date(c.last_synced_at).toLocaleString() : "never";

  const needsReconnect = (c: CalendarConnection) => c.last_sync_status === "reconnect_required";

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Calendar sync</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        Connect Google Calendar to sync events both ways. Sync runs when you press the button.
      </p>
      <button onClick={onConnect} disabled={connectGoogle.isPending}>
        {connectGoogle.isPending ? "Connecting…" : "Connect Google Calendar"}
      </button>
      {error && <p className="error">{error}</p>}
      <ul className="tag-manage-list">
        {(connections ?? []).map((c) => (
          <li key={c.id} style={{ flexWrap: "wrap" }}>
            <span>
              {c.external_account}
              <span style={{ color: "var(--muted)" }}> · last synced {lastSynced(c)}</span>
            </span>
            <span style={{ display: "flex", gap: "0.5rem" }}>
              {needsReconnect(c) ? (
                <button onClick={onConnect} disabled={connectGoogle.isPending}>
                  Reconnect
                </button>
              ) : (
                <button onClick={() => onSync(c.id)} disabled={syncingId === c.id}>
                  {syncingId === c.id ? "Syncing…" : "Sync now"}
                </button>
              )}
              <button className="danger" onClick={() => onDisconnect(c.id)}>
                Disconnect
              </button>
            </span>
            {needsReconnect(c) && (
              <p className="error" style={{ width: "100%", margin: "0.25rem 0 0" }}>
                Google connection expired — reconnect to resume syncing.
              </p>
            )}
            {c.last_sync_status === "error" && c.last_sync_error && (
              <p style={{ width: "100%", color: "var(--danger, #c0392b)", margin: "0.25rem 0 0" }}>
                Last sync failed: {c.last_sync_error}
              </p>
            )}
            {summaries[c.id] && (
              <p style={{ width: "100%", color: "var(--muted)", margin: "0.25rem 0 0" }}>
                {summarize(summaries[c.id])}
              </p>
            )}
          </li>
        ))}
        {connections?.length === 0 && (
          <li style={{ color: "var(--muted)" }}>No calendars connected.</li>
        )}
      </ul>
    </div>
  );
}
