import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../lib/api";
import type { User } from "../lib/types";

const update = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };
let user: User | null = null;

vi.mock("../lib/auth", () => ({
  useSession: () => ({ data: user }),
  useUpdateCurrency: () => update,
}));

import { CurrencyControl } from "../components/CurrencyControl";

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

describe("CurrencyControl", () => {
  it("shows the stored currency and saves a new one", async () => {
    render(<CurrencyControl />);
    expect(screen.getByLabelText(/currency/i)).toHaveValue("USD");
    fireEvent.change(screen.getByLabelText(/currency/i), { target: { value: "EUR" } });
    await waitFor(() => expect(update.mutateAsync).toHaveBeenCalledWith("EUR"));
  });

  it("includes a stored code that is outside the common list", () => {
    user = { ...(user as User), currency: "ZAR" };
    render(<CurrencyControl />);
    expect(screen.getByLabelText(/currency/i)).toHaveValue("ZAR");
  });

  it("shows the backend's message when saving fails", async () => {
    update.mutateAsync.mockRejectedValueOnce(new ApiError(422, "bad currency"));
    render(<CurrencyControl />);
    fireEvent.change(screen.getByLabelText(/currency/i), { target: { value: "EUR" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("bad currency");
  });
});
