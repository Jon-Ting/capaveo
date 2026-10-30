import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const connectMock = vi.fn();
const disconnectMock = vi.fn();
const runSyncMock = vi.fn();
let connectionsData: unknown[] = [];

vi.mock("../lib/sync", () => ({
  useConnections: () => ({ data: connectionsData }),
  useConnectGoogle: () => ({ mutateAsync: connectMock, isPending: false }),
  useDisconnect: () => ({ mutateAsync: disconnectMock }),
  useRunSync: () => ({ mutateAsync: runSyncMock }),
}));

import { ConnectionsManager } from "../components/ConnectionsManager";

const CONN = {
  id: "c1",
  provider: "google",
  external_account: "user@gmail.com",
  calendar_id: "primary",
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
  });

  it("shows an empty state when no calendars are connected", () => {
    render(<ConnectionsManager />);
    expect(screen.getByText(/no calendars connected/i)).toBeInTheDocument();
  });

  it("says that sync only pulls from Google", () => {
    render(<ConnectionsManager />);
    expect(screen.getByText(/sync pulls from google only/i)).toBeInTheDocument();
  });

  it("redirects to the Google consent URL on connect", async () => {
    const assign = vi.fn();
    Object.defineProperty(window, "location", {
      value: { assign },
      writable: true,
    });
    connectMock.mockResolvedValueOnce({ authorization_url: "https://accounts.google.com/o/oauth2" });

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /connect google/i }));

    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://accounts.google.com/o/oauth2"));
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

  it("confirms before disconnecting", async () => {
    connectionsData = [CONN];
    disconnectMock.mockResolvedValueOnce(undefined);

    render(<ConnectionsManager />);
    fireEvent.click(screen.getByRole("button", { name: /disconnect/i }));
    // Confirm gate is shown; nothing disconnected yet.
    expect(screen.getByRole("alertdialog", { name: /disconnect calendar/i })).toBeInTheDocument();
    expect(disconnectMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("alertdialog").querySelector("button.danger")!);
    await waitFor(() => expect(disconnectMock).toHaveBeenCalledWith("c1"));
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
});
