import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../lib/api";
import type { User } from "../lib/types";

const update = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };
let user: User | null = null;

vi.mock("../lib/auth", () => ({
  useSession: () => ({ data: user }),
  useUpdateTimeZone: () => update,
}));
// Pin the browser's zone so the test doesn't depend on the machine's zone.
vi.mock("../lib/timezone", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../lib/timezone")>()),
  browserTimeZone: () => "Australia/Sydney",
}));

import { TimeZoneControl } from "../components/TimeZoneControl";

beforeEach(() => {
  update.mutateAsync.mockReset().mockResolvedValue({});
  user = {
    id: "u1",
    email: "jon@example.com",
    timezone: "UTC",
    currency: "USD",
    sustainable_weekly_energy: null,
  };
});

describe("TimeZoneControl", () => {
  it("shows the stored zone and offers the browser's zone when they differ", async () => {
    render(<TimeZoneControl />);
    expect(screen.getByLabelText(/time zone/i)).toHaveValue("UTC");
    fireEvent.click(screen.getByRole("button", { name: "Use Australia/Sydney" }));
    await waitFor(() => expect(update.mutateAsync).toHaveBeenCalledWith("Australia/Sydney"));
  });

  it("saves a zone picked from the list", async () => {
    render(<TimeZoneControl />);
    fireEvent.change(screen.getByLabelText(/time zone/i), {
      target: { value: "America/Chicago" },
    });
    await waitFor(() => expect(update.mutateAsync).toHaveBeenCalledWith("America/Chicago"));
  });

  it("hides the browser-zone button when the zones match", () => {
    user = {
      id: "u1",
      email: "jon@example.com",
      timezone: "Australia/Sydney",
      currency: "USD",
      sustainable_weekly_energy: null,
    };
    render(<TimeZoneControl />);
    expect(screen.getByLabelText(/time zone/i)).toHaveValue("Australia/Sydney");
    expect(screen.queryByRole("button", { name: /^use/i })).not.toBeInTheDocument();
  });

  it("shows the backend's message when saving fails", async () => {
    update.mutateAsync.mockRejectedValueOnce(new ApiError(422, "Unknown time zone: Mars/Base"));
    render(<TimeZoneControl />);
    fireEvent.click(screen.getByRole("button", { name: "Use Australia/Sydney" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unknown time zone: Mars/Base");
  });
});
