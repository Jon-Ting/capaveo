import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn() }),
}));

const downloadFile = vi.fn().mockResolvedValue(undefined);
vi.mock("../lib/api", () => ({ downloadFile: (...a: unknown[]) => downloadFile(...a) }));

vi.mock("../lib/auth", () => ({
  useSession: () => ({ data: { id: "u1", email: "jon@example.com" } }),
  useLogout: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

// The zone picker has its own tests (timezonecontrol.test.tsx).
vi.mock("../components/TimeZoneControl", () => ({
  TimeZoneControl: () => <div data-testid="tz-control" />,
}));

// Isolate NavBar from the modal's data hooks; assert it mounts on demand.
vi.mock("../components/EventModal", () => ({
  EventModal: ({ onClose }: { onClose: () => void }) => (
    <div role="dialog" aria-label="Event editor">
      <button onClick={onClose}>close-mock</button>
    </div>
  ),
}));

import { NavBar } from "../components/NavBar";

describe("NavBar", () => {
  it("shows the user email, the time zone picker and an export button", () => {
    render(<NavBar />);
    expect(screen.getByText("jon@example.com")).toBeInTheDocument();
    expect(screen.getByTestId("tz-control")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /export csv/i })).toBeInTheDocument();
  });

  it("triggers a CSV download on export click", async () => {
    downloadFile.mockResolvedValueOnce(undefined);
    render(<NavBar />);
    fireEvent.click(screen.getByRole("button", { name: /export csv/i }));
    await waitFor(() =>
      expect(downloadFile).toHaveBeenCalledWith("/events/export.csv", "events.csv")
    );
  });

  it("confirms a successful export", async () => {
    downloadFile.mockResolvedValueOnce(undefined);
    render(<NavBar />);
    fireEvent.click(screen.getByRole("button", { name: /export csv/i }));
    expect(await screen.findByRole("status")).toHaveTextContent(/export ready/i);
  });

  it("shows an error when the export fails", async () => {
    downloadFile.mockRejectedValueOnce(new Error("Server unavailable"));
    render(<NavBar />);
    fireEvent.click(screen.getByRole("button", { name: /export csv/i }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/export failed/i);
    // Button is reset and no success message is shown.
    expect(screen.getByRole("button", { name: /export csv/i })).not.toBeDisabled();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("renders the brand as a link to the dashboard", () => {
    render(<NavBar />);
    const brand = screen.getByRole("link", { name: /capaveo/i });
    expect(brand).toHaveAttribute("href", "/dashboard");
  });

  it("opens the event modal from the persistent New event action", () => {
    render(<NavBar />);
    // No dialog until the action is used.
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /new event/i }));
    expect(screen.getByRole("dialog", { name: /event editor/i })).toBeInTheDocument();
  });
});
