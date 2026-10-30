"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useConnectGoogle, useConnections, useDisconnect, useRunSync } from "../lib/sync";
import type { CalendarConnection, SyncSummary } from "../lib/types";
import { ConfirmDialog } from "./ConfirmDialog";
import { QueryError } from "./QueryState";

function summarize(s: SyncSummary): string {
  const dir = (d: SyncSummary["inbound"]) =>
    `+${d.created} ~${d.updated} -${d.deleted}` + (d.skipped ? ` (${d.skipped} skipped)` : "");
  return `In: ${dir(s.inbound)} · Out: ${dir(s.outbound)}`;
}

export function ConnectionsManager() {
  const { data: connections, isError: connectionsError, refetch: refetchConnections } =
    useConnections();
  const connectGoogle = useConnectGoogle();
  const disconnect = useDisconnect();
  const runSync = useRunSync();

  const [error, setError] = useState<string | null>(null);
  const [summaries, setSummaries] = useState<Record<string, SyncSummary>>({});
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [pendingDisconnect, setPendingDisconnect] = useState<CalendarConnection | null>(null);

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

  const confirmDisconnect = async () => {
    if (!pendingDisconnect) return;
    const id = pendingDisconnect.id;
    setError(null);
    try {
      await disconnect.mutateAsync(id);
      setSummaries((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
      setPendingDisconnect(null);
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
        Connect Google Calendar to import its events. Sync pulls from Google only, so changes
        you make here aren&apos;t sent back. Sync runs when you press the button.
      </p>
      <button onClick={onConnect} disabled={connectGoogle.isPending} aria-busy={connectGoogle.isPending}>
        {connectGoogle.isPending ? "Connecting…" : "Connect Google Calendar"}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {connectionsError ? (
        <QueryError message="Couldn't load your calendar connections." onRetry={refetchConnections} />
      ) : (
        <ul className="tag-manage-list">
          {(connections ?? []).map((c) => (
          <li key={c.id} style={{ flexWrap: "wrap" }}>
            <span>
              {c.external_account}
              <span style={{ color: "var(--muted)" }}> · last synced {lastSynced(c)}</span>
            </span>
            <span style={{ display: "flex", gap: "0.5rem" }}>
              {needsReconnect(c) ? (
                <button
                  onClick={onConnect}
                  disabled={connectGoogle.isPending}
                  aria-busy={connectGoogle.isPending}
                >
                  Reconnect
                </button>
              ) : (
                <button
                  onClick={() => onSync(c.id)}
                  disabled={syncingId === c.id}
                  aria-busy={syncingId === c.id}
                >
                  {syncingId === c.id ? "Syncing…" : "Sync now"}
                </button>
              )}
              <button className="danger" onClick={() => setPendingDisconnect(c)}>
                Disconnect
              </button>
            </span>
            {needsReconnect(c) && (
              <p className="error" role="alert" style={{ width: "100%", margin: "0.25rem 0 0" }}>
                Google connection expired — reconnect to resume syncing.
              </p>
            )}
            {c.last_sync_status === "error" && c.last_sync_error && (
              <p
                role="alert"
                style={{ width: "100%", color: "var(--danger, #c0392b)", margin: "0.25rem 0 0" }}
              >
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
      )}
      {pendingDisconnect && (
        <ConfirmDialog
          title="Disconnect calendar?"
          message={
            <p style={{ margin: 0 }}>
              Disconnect {pendingDisconnect.external_account}? Syncing stops until you reconnect.
            </p>
          }
          confirmLabel="Disconnect"
          busy={disconnect.isPending}
          onConfirm={confirmDisconnect}
          onCancel={() => setPendingDisconnect(null)}
        />
      )}
    </div>
  );
}
