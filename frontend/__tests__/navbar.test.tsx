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

import { NavBar } from "../components/NavBar";

describe("NavBar", () => {
  it("shows the user email and an export button", () => {
    render(<NavBar />);
    expect(screen.getByText("jon@example.com")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /export csv/i })).toBeInTheDocument();
  });

  it("triggers a CSV download on export click", async () => {
    render(<NavBar />);
    fireEvent.click(screen.getByRole("button", { name: /export csv/i }));
    await waitFor(() =>
      expect(downloadFile).toHaveBeenCalledWith("/events/export.csv", "events.csv")
    );
  });
});
