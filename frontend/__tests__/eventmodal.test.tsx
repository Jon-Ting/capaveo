import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// Mock the data hooks so the modal renders without a real backend.
const createMut = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };
const updateMut = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };

const editEvent = {
  id: "e1",
  title: "Past meeting",
  description: null,
  start_at: "2026-01-05T09:00:00Z",
  end_at: "2026-01-05T11:00:00Z",
  all_day: false,
  tz: "UTC",
  rrule: null,
  duration_hours: 2,
  costs: [{ resource_key: "energy", estimated_amount: "5.00", actual_amount: "8.00" }],
  tags: [],
};

vi.mock("../lib/events", () => ({
  useEvent: (id: string | null) => ({ data: id ? editEvent : undefined }),
  useTags: () => ({ data: [{ id: "t1", name: "Family", color: "#888888", kind: "people" }] }),
  useCreateEvent: () => createMut,
  useUpdateEvent: () => updateMut,
  useDeleteEvent: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCreateTag: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

import { EventModal } from "../components/EventModal";

describe("EventModal (create mode)", () => {
  it("renders the create form with cost and tag fields", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    expect(screen.getByRole("heading", { name: /new event/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/title/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/energy/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/money/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/repeat/i)).toBeInTheDocument();
    // Existing tag shows as a selectable chip.
    expect(screen.getByRole("button", { name: "Family" })).toBeInTheDocument();
  });

  it("submits a created event with title and costs", async () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Dentist" } });
    fireEvent.change(screen.getByLabelText(/energy/i), { target: { value: "-2" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(createMut.mutateAsync).toHaveBeenCalled());
    const arg = createMut.mutateAsync.mock.calls[0][0];
    expect(arg.title).toBe("Dentist");
    expect(arg.costs).toContainEqual({ resource_key: "energy", estimated_amount: "-2" });
  });

  it("does not show the actuals section in create mode", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    expect(screen.queryByText(/log what it really cost/i)).not.toBeInTheDocument();
  });
});

describe("EventModal (edit mode) actuals", () => {
  it("shows actuals section seeded from the event and variance", () => {
    render(<EventModal eventId="e1" onClose={() => {}} />);
    expect(screen.getByText(/log what it really cost/i)).toBeInTheDocument();
    const actualEnergy = screen.getByLabelText(/actual energy/i) as HTMLInputElement;
    expect(actualEnergy.value).toBe("8.00");
    // Variance: actual 8 vs est 5 => +3.0
    expect(screen.getByText(/\+3\.0/)).toBeInTheDocument();
  });

  it("submits actuals on update", async () => {
    render(<EventModal eventId="e1" onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());
    const arg = updateMut.mutateAsync.mock.calls[0][0].input;
    const energyCost = arg.costs.find((c: { resource_key: string }) => c.resource_key === "energy");
    expect(energyCost.actual_amount).toBe("8.00");
  });
});
