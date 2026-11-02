import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { User } from "../lib/types";

const update = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };
let user: User | null = null;

vi.mock("../lib/auth", () => ({
  useSession: () => ({ data: user }),
  useUpdateSustainableEnergy: () => update,
}));

import { SustainableEnergyControl } from "../components/SustainableEnergyControl";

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

describe("SustainableEnergyControl", () => {
  it("saves a typed level", async () => {
    render(<SustainableEnergyControl />);
    fireEvent.change(screen.getByLabelText(/level per week/i), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await waitFor(() => expect(update.mutateAsync).toHaveBeenCalledWith("15"));
  });

  it("shows the stored target and clears it with null", async () => {
    user = {
      id: "u1",
      email: "jon@example.com",
      timezone: "UTC",
      currency: "USD",
      sustainable_weekly_energy: "8",
    };
    render(<SustainableEnergyControl />);
    expect(screen.getByLabelText(/level per week/i)).toHaveValue(8);
    fireEvent.click(screen.getByRole("button", { name: /clear/i }));
    await waitFor(() => expect(update.mutateAsync).toHaveBeenCalledWith(null));
  });

  it("offers no Clear button when there is no target", () => {
    render(<SustainableEnergyControl />);
    expect(screen.queryByRole("button", { name: /clear/i })).not.toBeInTheDocument();
  });
});
