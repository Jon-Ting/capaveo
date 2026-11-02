import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const connectMock = vi.fn();
const disconnectMock = vi.fn();
const runSyncMock = vi.fn();
let connectionsData: unknown[] = [];
let syncConfigData: { google_configured: boolean } | undefined = { google_configured: true };

vi.mock("../lib/sync", () => ({
  useConnections: () => ({ data: connectionsData }),
  useSyncConfig: () => ({ data: syncConfigData }),
  useConnectGoogle: () => ({ mutateAsync: connectMock, isPending: false }),
  useDisconnect: () => ({ mutateAsync: disconnectMock }),
  useRunSync: () => ({ mutateAsync: runSyncMock }),
}));

/** Stub window.location so useCallbackStatus can read search/pathname, plus an assign spy. */
function stubLocation(search = ""): ReturnType<typeof vi.fn> {
  const assign = vi.fn();
  Object.defineProperty(window, "location", {
    value: { assign, search, pathname: "/dashboard", href: `http://localhost/dashboard${search}` },
    writable: true,
  });
  return assign;
}

import { ConnectionsManager } from "../components/ConnectionsManager";

const CONN = {
  id: "c1",
  provider: "google",
  external_account: "user@gmail.com",
  calendar_id: "primary",
  disconnected_at: null,
  last_synced_at: null,
  last_sync_status: null,
  last_sync_error: null,
  last_error_at: null,
};

function emptySummary(overrides = {}) {
  const zero = { created: 0, updated: 0, deleted: 0, skipped: 0, errors: [] };
  return { inbound: { ...zero }, outbound: { ...zero }, ...overrides };
}

describe("ConnectionsManager", () => {
  beforeEach(() => {
    connectMock.mockReset();
    disconnectMock.mockReset();
    runSyncMock.mockReset();
    connectionsData = [];
    syncConfigData = { google_configured: true };
    stubLocation();
    window.history.replaceState = vi.fn();
  });

  it("shows an empty state when no calendars are connected", () => {
    render(<ConnectionsManager />);
    expect(screen.getByText(/no calendars connected/i)).toBeInTheDocument();
  });

  it("says that sync only pulls from Google", () => {
    render(<ConnectionsManager />);
    expect(screen.getByText(/sync pulls from google only/i)).toBeInTheDocument();
  });

  it("asks whether to copy existing events, then redirects to the consent URL", async () => {
    const assign = stubLocation();
    connectMock.mockResolvedValueOnce({ authorization_url: "https://accounts.google.com/o/oauth2" });

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /connect google/i }));

    // A choice is shown first; nothing connected yet.
    expect(
      screen.getByRole("alertdialog", { name: /copy your existing events/i })
    ).toBeInTheDocument();
    expect(connectMock).not.toHaveBeenCalled();

    // "Only import from Google" connects with push_existing = false.
    fireEvent.click(screen.getByRole("button", { name: /only import from google/i }));
    await waitFor(() => expect(connectMock).toHaveBeenCalledWith(false));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2"));
  });

  it("connects with push_existing = true when the user chooses to copy", async () => {
    stubLocation();
    connectMock.mockResolvedValueOnce({ authorization_url: "https://accounts.google.com/o/oauth2" });

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /connect google/i }));
    fireEvent.click(screen.getByRole("button", { name: /copy my events/i }));

    await waitFor(() => expect(connectMock).toHaveBeenCalledWith(true));
  });

  it("lists a connection and shows the sync summary after Sync now", async () => {
    connectionsData = [CONN];
    runSyncMock.mockResolvedValueOnce(
      emptySummary({
        inbound: { created: 2, updated: 1, deleted: 0, skipped: 1, errors: [] },
        outbound: { created: 1, updated: 0, deleted: 0, skipped: 0, errors: [] },
      })
    );

    render(<ConnectionsManager />);
    expect(screen.getByText(/user@gmail.com/)).toBeInTheDocument();
    expect(screen.getByText(/last synced never/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /sync now/i }));

    await waitFor(() => expect(runSyncMock).toHaveBeenCalledWith("c1"));
    // In: +2 ~1 -0 (1 skipped) · Out: +1 ~0 -0
    expect(await screen.findByText(/In: \+2 ~1 -0 \(1 skipped\)/)).toBeInTheDocument();
    expect(screen.getByText(/Out: \+1 ~0 -0/)).toBeInTheDocument();
  });

  it("names each skipped event and its reason in the sync summary", async () => {
    connectionsData = [CONN];
    runSyncMock.mockResolvedValueOnce(
      emptySummary({
        outbound: {
          created: 1,
          updated: 0,
          deleted: 0,
          skipped: 1,
          errors: [{ ref: "Dinner with Alex", reason: "couldn't be saved to the calendar" }],
        },
      })
    );

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /sync now/i }));

    expect(
      await screen.findByText(/Dinner with Alex — couldn't be saved to the calendar/)
    ).toBeInTheDocument();
  });

  it("confirms before disconnecting and keeps events by default", async () => {
    connectionsData = [CONN];
    disconnectMock.mockResolvedValueOnce(undefined);

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /disconnect/i }));
    // Confirm gate is shown; nothing disconnected yet.
    expect(screen.getByRole("alertdialog", { name: /disconnect calendar/i })).toBeInTheDocument();
    expect(disconnectMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("alertdialog").querySelector("button.danger")!);
    // Default: keep imported events.
    await waitFor(() =>
      expect(disconnectMock).toHaveBeenCalledWith({ id: "c1", removeEvents: false })
    );
  });

  it("removes imported events when the user opts in", async () => {
    connectionsData = [CONN];
    disconnectMock.mockResolvedValueOnce(undefined);

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /disconnect/i }));
    fireEvent.click(screen.getByRole("checkbox", { name: /also remove the events/i }));
    fireEvent.click(screen.getByRole("alertdialog").querySelector("button.danger")!);

    await waitFor(() =>
      expect(disconnectMock).toHaveBeenCalledWith({ id: "c1", removeEvents: true })
    );
  });

  it("shows a disconnected connection as reconnectable, keeping its events", () => {
    connectionsData = [{ ...CONN, disconnected_at: "2026-11-02T00:00:00Z" }];

    render(<ConnectionsManager />);
    expect(screen.getByRole("button", { name: /reconnect/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /sync now/i })).not.toBeInTheDocument();
    expect(screen.getByText(/your imported events were kept/i)).toBeInTheDocument();
  });

  it("does not disconnect when the confirm is cancelled", () => {
    connectionsData = [CONN];
    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /disconnect/i }));
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(disconnectMock).not.toHaveBeenCalled();
  });

  it("shows an error when sync fails", async () => {
    connectionsData = [CONN];
    const { ApiError } = await import("../lib/api");
    runSyncMock.mockRejectedValueOnce(new ApiError(502, "Sync failed"));

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /sync now/i }));

    expect(await screen.findByText(/sync failed/i)).toBeInTheDocument();
  });

  it("offers Reconnect (not Sync now) when the credential expired", () => {
    connectionsData = [
      { ...CONN, last_sync_status: "reconnect_required", last_sync_error: "credential invalid" },
    ];

    render(<ConnectionsManager />);
    expect(screen.getByRole("button", { name: /reconnect/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /sync now/i })).not.toBeInTheDocument();
    expect(screen.getByText(/reconnect to resume syncing/i)).toBeInTheDocument();
  });

  it("surfaces the last sync error for a transient failure", () => {
    connectionsData = [
      { ...CONN, last_sync_status: "error", last_sync_error: "failed to fetch external changes" },
    ];

    render(<ConnectionsManager />);
    expect(screen.getByText(/failed to fetch external changes/i)).toBeInTheDocument();
    // A transient error still allows a manual retry.
    expect(screen.getByRole("button", { name: /sync now/i })).toBeInTheDocument();
  });

  it("hides the connect button and explains when Google isn't configured", () => {
    syncConfigData = { google_configured: false };

    render(<ConnectionsManager />);
    expect(screen.queryByRole("button", { name: /connect google/i })).not.toBeInTheDocument();
    expect(screen.getByText(/isn't configured on this server/i)).toBeInTheDocument();
  });

  it("still shows the connect button while the config is loading", () => {
    syncConfigData = undefined;

    render(<ConnectionsManager />);
    expect(screen.getByRole("button", { name: /connect google/i })).toBeInTheDocument();
  });

  it("shows a success banner after the OAuth callback redirect", () => {
    stubLocation("?sync=connected");

    render(<ConnectionsManager />);
    expect(screen.getByText(/google calendar connected/i)).toBeInTheDocument();
  });

  it("shows an error banner when the callback reports a failure", () => {
    stubLocation("?sync=error&reason=connect_failed");

    render(<ConnectionsManager />);
    expect(screen.getByText(/couldn't connect your google account/i)).toBeInTheDocument();
  });

  it("explains an invalid-state callback error", () => {
    stubLocation("?sync=error&reason=invalid_state");

    render(<ConnectionsManager />);
    expect(screen.getByText(/invalid or expired/i)).toBeInTheDocument();
  });
});
