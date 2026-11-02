"use client";

import { useEffect, useState } from "react";

import { ApiError } from "../lib/api";
import {
  useConnectGoogle,
  useConnections,
  useDisconnect,
  useRunSync,
  useSyncConfig,
} from "../lib/sync";
import type { CalendarConnection, SyncSummary } from "../lib/types";
import { ConfirmDialog } from "./ConfirmDialog";
import { QueryError } from "./QueryState";

// Human wording for the `?sync=` status the OAuth callback redirects back with.
const CALLBACK_ERRORS: Record<string, string> = {
  invalid_state: "That connection link was invalid or expired. Please try connecting again.",
  connect_failed: "Couldn't connect your Google account. Please try again.",
};

/** Read the OAuth callback status from the URL, then strip it so a reload is clean. */
function useCallbackStatus(): { kind: "connected" | "error"; message?: string } | null {
  const [status, setStatus] = useState<
    { kind: "connected" | "error"; message?: string } | null
  >(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const sync = params.get("sync");
    if (sync !== "connected" && sync !== "error") return;
    if (sync === "connected") {
      setStatus({ kind: "connected" });
    } else {
      const reason = params.get("reason") ?? "";
      setStatus({ kind: "error", message: CALLBACK_ERRORS[reason] ?? CALLBACK_ERRORS.connect_failed });
    }
    // Drop the query so the banner doesn't reappear on refresh or navigation.
    params.delete("sync");
    params.delete("reason");
    const query = params.toString();
    window.history.replaceState(
      null,
      "",
      window.location.pathname + (query ? `?${query}` : "")
    );
  }, []);

  return status;
}

function summarize(s: SyncSummary): string {
  const dir = (d: SyncSummary["inbound"]) =>
    `+${d.created} ~${d.updated} -${d.deleted}` + (d.skipped ? ` (${d.skipped} skipped)` : "");
  return `In: ${dir(s.inbound)} · Out: ${dir(s.outbound)}`;
}

/** Flatten both directions' per-event skip reasons so the user sees which events failed. */
function syncErrors(s: SyncSummary): SyncSummary["inbound"]["errors"] {
  return [...s.inbound.errors, ...s.outbound.errors];
}

export function ConnectionsManager() {
  const { data: connections, isError: connectionsError, refetch: refetchConnections } =
    useConnections();
  const { data: syncConfig } = useSyncConfig();
  const connectGoogle = useConnectGoogle();
  const disconnect = useDisconnect();
  const runSync = useRunSync();
  const callbackStatus = useCallbackStatus();

  // Treat an unknown config as configured so a transient load doesn't hide the button;
  // only an explicit `false` disables connecting.
  const googleConfigured = syncConfig?.google_configured !== false;

  const [error, setError] = useState<string | null>(null);
  const [summaries, setSummaries] = useState<Record<string, SyncSummary>>({});
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [pendingDisconnect, setPendingDisconnect] = useState<CalendarConnection | null>(null);
  const [removeEvents, setRemoveEvents] = useState(false);
  const [askCopyExisting, setAskCopyExisting] = useState(false);

  const onConnect = async (pushExisting: boolean) => {
    setError(null);
    setAskCopyExisting(false);
    try {
      const { authorization_url } = await connectGoogle.mutateAsync(pushExisting);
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
      await disconnect.mutateAsync({ id, removeEvents });
      setSummaries((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
      setPendingDisconnect(null);
      setRemoveEvents(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not disconnect");
    }
  };

  const lastSynced = (c: CalendarConnection) =>
    c.last_synced_at ? new Date(c.last_synced_at).toLocaleString() : "never";

  const isDisconnected = (c: CalendarConnection) => c.disconnected_at !== null;
  const needsReconnect = (c: CalendarConnection) =>
    c.last_sync_status === "reconnect_required" || isDisconnected(c);

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Calendar sync</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        Connect Google Calendar to import its events. Sync pulls from Google only, so changes
        you make here aren&apos;t sent back. Sync runs when you press the button.
      </p>
      {callbackStatus?.kind === "connected" && (
        <p role="status" style={{ color: "var(--muted)" }}>
          Google Calendar connected. Press “Sync now” to import your events.
        </p>
      )}
      {callbackStatus?.kind === "error" && (
        <p className="error" role="alert">
          {callbackStatus.message}
        </p>
      )}
      {googleConfigured ? (
        <button
          onClick={() => setAskCopyExisting(true)}
          disabled={connectGoogle.isPending}
          aria-busy={connectGoogle.isPending}
        >
          {connectGoogle.isPending ? "Connecting…" : "Connect Google Calendar"}
        </button>
      ) : (
        <p style={{ color: "var(--muted)" }}>
          Google Calendar isn&apos;t configured on this server, so connecting is unavailable.
        </p>
      )}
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
                  onClick={() => onConnect(false)}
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
            {isDisconnected(c) ? (
              <p style={{ width: "100%", color: "var(--muted)", margin: "0.25rem 0 0" }}>
                Disconnected — your imported events were kept. Reconnect to resume syncing.
              </p>
            ) : (
              needsReconnect(c) && (
                <p className="error" role="alert" style={{ width: "100%", margin: "0.25rem 0 0" }}>
                  Google connection expired — reconnect to resume syncing.
                </p>
              )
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
              <div
                role="status"
                style={{ width: "100%", color: "var(--muted)", margin: "0.25rem 0 0" }}
              >
                <p style={{ margin: 0 }}>{summarize(summaries[c.id])}</p>
                {syncErrors(summaries[c.id]).length > 0 && (
                  <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.25rem" }}>
                    {syncErrors(summaries[c.id])
                      .slice(0, 10)
                      .map((e, i) => (
                        <li key={`${e.ref}-${i}`}>
                          {e.ref} — {e.reason}
                        </li>
                      ))}
                  </ul>
                )}
              </div>
            )}
          </li>
        ))}
          {connections?.length === 0 && (
            <li style={{ color: "var(--muted)" }}>No calendars connected.</li>
          )}
        </ul>
      )}
      {askCopyExisting && (
        <ConfirmDialog
          title="Copy your existing events to Google?"
          message={
            <p style={{ margin: 0 }}>
              Your existing Capaveo events can be copied into this Google calendar, or you can
              leave them here and only import from Google. You can change what you sync later.
            </p>
          }
          cancelLabel="Only import from Google"
          confirmLabel="Copy my events"
          busy={connectGoogle.isPending}
          onConfirm={() => onConnect(true)}
          onCancel={() => onConnect(false)}
        />
      )}
      {pendingDisconnect && (
        <ConfirmDialog
          title="Disconnect calendar?"
          message={
            <div style={{ margin: 0 }}>
              <p style={{ marginTop: 0 }}>
                Disconnect {pendingDisconnect.external_account}? Syncing stops until you reconnect.
              </p>
              <label style={{ display: "flex", gap: "0.5rem", alignItems: "flex-start" }}>
                <input
                  type="checkbox"
                  checked={removeEvents}
                  onChange={(e) => setRemoveEvents(e.target.checked)}
                />
                <span>
                  Also remove the events imported from this calendar. Leave unchecked to keep
                  them (and re-link them if you reconnect).
                </span>
              </label>
            </div>
          }
          confirmLabel={removeEvents ? "Disconnect and remove" : "Disconnect"}
          busy={disconnect.isPending}
          onConfirm={confirmDisconnect}
          onCancel={() => {
            setPendingDisconnect(null);
            setRemoveEvents(false);
          }}
        />
      )}
    </div>
  );
}
