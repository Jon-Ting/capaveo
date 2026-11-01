import { render, screen, fireEvent, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// Mock the data hooks so the modal renders without a real backend.
const createMut = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };
const updateMut = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };
const deleteMut = { mutateAsync: vi.fn().mockResolvedValue(undefined), isPending: false };
const cancelOccMut = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };
const setActualsMut = { mutateAsync: vi.fn().mockResolvedValue({}), isPending: false };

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
  costs: [{ resource_key: "energy", estimated_amount: "5.00" }],
  tags: [],
};
// The calendar passes the clicked occurrence's start; a one-off event's is its start.
const EDIT_OCCURRENCE = "2026-01-05T09:00:00Z";

// Actuals logged per occurrence: e1 has energy 8 on its one occurrence, others none.
// Cached so each render sees the same object, as TanStack Query's data would be.
const loggedActuals = new Map<string, unknown>();
function actualsFor(id: string, occurrenceStart: string) {
  const key = `${id}|${occurrenceStart}`;
  if (!loggedActuals.has(key)) {
    loggedActuals.set(key, {
      event_id: id,
      occurrence_start: occurrenceStart,
      actuals: id === "e1" ? [{ resource_key: "energy", actual_amount: "8.00" }] : [],
    });
  }
  return loggedActuals.get(key);
}

const recurringEvent = {
  ...editEvent,
  id: "r1",
  title: "Weekly sync",
  rrule: "FREQ=WEEKLY;INTERVAL=2;COUNT=5",
  costs: [],
};

// A zone that is neither test run's browser zone (UTC, Australia/Sydney).
const chicagoEvent = { ...editEvent, id: "c1", tz: "America/Chicago" };

let eventForId: (id: string) => typeof editEvent | typeof recurringEvent = () => editEvent;

vi.mock("../lib/events", () => ({
  useEvent: (id: string | null) => ({ data: id ? eventForId(id) : undefined }),
  useOccurrenceActuals: (id: string | null, occurrenceStart?: string) => ({
    data: id && occurrenceStart ? actualsFor(id, occurrenceStart) : undefined,
  }),
  useTags: () => ({ data: [{ id: "t1", name: "Family", color: "#888888", kind: "people" }] }),
  useCreateEvent: () => createMut,
  useUpdateEvent: () => updateMut,
  useDeleteEvent: () => deleteMut,
  useCancelOccurrence: () => cancelOccMut,
  useSetOccurrenceActuals: () => setActualsMut,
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
    expect(screen.getByRole("checkbox", { name: /repeats/i })).toBeInTheDocument();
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

describe("EventModal all-day", () => {
  it("switches start/end to date inputs when All day is toggled on", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const start = screen.getByLabelText(/^start$/i) as HTMLInputElement;
    expect(start.type).toBe("datetime-local");
    fireEvent.click(screen.getByRole("checkbox", { name: /all day/i }));
    expect((screen.getByLabelText(/^start$/i) as HTMLInputElement).type).toBe("date");
    expect((screen.getByLabelText(/^end$/i) as HTMLInputElement).type).toBe("date");
  });

  it("creates an all-day event stored at local midnight of the picked date", async () => {
    createMut.mutateAsync.mockClear();
    render(<EventModal eventId={null} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Leave" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /all day/i }));
    fireEvent.change(screen.getByLabelText(/^start$/i), { target: { value: "2026-12-21" } });
    fireEvent.change(screen.getByLabelText(/^end$/i), { target: { value: "2026-12-24" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(createMut.mutateAsync).toHaveBeenCalled());
    const arg = createMut.mutateAsync.mock.calls[0][0];
    expect(arg.all_day).toBe(true);
    // Stored as the local midnight of the date; its local date round-trips.
    expect(new Date(arg.start_at)).toEqual(new Date("2026-12-21T00:00:00"));
    expect(new Date(arg.end_at)).toEqual(new Date("2026-12-24T00:00:00"));
  });

  it("seeds an all-day event with date inputs in edit mode", () => {
    const allDayEvent = {
      ...editEvent,
      id: "ad1",
      all_day: true,
      start_at: new Date("2026-12-21T00:00:00").toISOString(),
      end_at: new Date("2026-12-24T00:00:00").toISOString(),
    };
    eventForId = () => allDayEvent;
    render(<EventModal eventId="ad1" onClose={() => {}} />);
    expect(screen.getByRole("checkbox", { name: /all day/i })).toBeChecked();
    const start = screen.getByLabelText(/^start$/i) as HTMLInputElement;
    expect(start.type).toBe("date");
    expect(start.value).toBe("2026-12-21");
    eventForId = () => editEvent;
  });
});

describe("EventModal start/end validation", () => {
  const fillEvent = (start: string, end: string) => {
    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Workshop" } });
    fireEvent.change(screen.getByLabelText(/^start$/i), { target: { value: start } });
    fireEvent.change(screen.getByLabelText(/^end$/i), { target: { value: end } });
  };

  it("blocks saving when End is before Start and says why", () => {
    createMut.mutateAsync.mockClear();
    render(<EventModal eventId={null} onClose={() => {}} />);
    fillEvent("2026-11-04T10:00", "2026-11-04T09:00");
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(screen.getByRole("alert")).toHaveTextContent("End must be after start");
    expect(createMut.mutateAsync).not.toHaveBeenCalled();
  });

  it("clears the error on edit and saves once End is no longer before Start", async () => {
    createMut.mutateAsync.mockClear();
    render(<EventModal eventId={null} onClose={() => {}} />);
    fillEvent("2026-11-04T10:00", "2026-11-04T09:00");
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    expect(screen.getByRole("alert")).toBeInTheDocument();
    // End equal to Start is allowed, as in the backend.
    fireEvent.change(screen.getByLabelText(/^end$/i), { target: { value: "2026-11-04T10:00" } });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(createMut.mutateAsync).toHaveBeenCalled());
  });
});

describe("EventModal time zone", () => {
  it("sends the browser's zone for a new event", async () => {
    createMut.mutateAsync.mockClear();
    render(<EventModal eventId={null} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Dentist" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(createMut.mutateAsync).toHaveBeenCalled());
    expect(createMut.mutateAsync.mock.calls[0][0].tz).toBe(
      Intl.DateTimeFormat().resolvedOptions().timeZone
    );
  });

  it("keeps the event's own zone on edit", async () => {
    eventForId = () => chicagoEvent;
    updateMut.mutateAsync.mockClear();
    render(<EventModal eventId="c1" onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());
    expect(updateMut.mutateAsync.mock.calls[0][0].input.tz).toBe("America/Chicago");
    eventForId = () => editEvent;
  });
});

describe("EventModal tag toggle accessibility", () => {
  it("exposes aria-pressed on tag chips and toggles it on click", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const chip = screen.getByRole("button", { name: "Family" });
    expect(chip).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(chip);
    expect(chip).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(chip);
    expect(chip).toHaveAttribute("aria-pressed", "false");
  });
});

describe("EventModal tag creation clarity", () => {
  it("explains that adding a tag creates a global tag immediately, near the add-tag control", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const addBtn = screen.getByRole("button", { name: /add tag/i });
    const hint = screen.getByText(/creates it right away as a global tag/i);
    expect(hint).toBeInTheDocument();
    // It should mention that the tag persists even if the event is cancelled.
    expect(hint).toHaveTextContent(/stays even if you cancel/i);
    // And point users to the Tags panel for color / people-kind.
    expect(hint).toHaveTextContent(/Tags panel/i);
    // Rendered adjacent to the add-tag control.
    expect(addBtn.compareDocumentPosition(hint) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("EventModal focus management", () => {
  it("autofocuses the title field on open", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    expect(screen.getByLabelText(/title/i)).toHaveFocus();
  });

  it("labels the dialog via its heading", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    // aria-labelledby should resolve the dialog's accessible name to the heading text.
    expect(screen.getByRole("dialog", { name: /new event/i })).toBeInTheDocument();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(<EventModal eventId={null} onClose={onClose} />);
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  it("traps Tab: from the last element focus wraps to the first", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const dialog = screen.getByRole("dialog");
    const focusables = dialog.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    );
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    last.focus();
    expect(last).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(first).toHaveFocus();
  });

  it("traps Shift+Tab: from the first element focus wraps to the last", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const dialog = screen.getByRole("dialog");
    const focusables = dialog.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    );
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    first.focus();
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(last).toHaveFocus();
  });

  it("restores focus to the triggering element on close", () => {
    const trigger = document.createElement("button");
    trigger.textContent = "Open";
    document.body.appendChild(trigger);
    trigger.focus();
    expect(trigger).toHaveFocus();

    const onClose = vi.fn();
    const { unmount } = render(<EventModal eventId={null} onClose={onClose} />);
    // Modal grabbed focus.
    expect(trigger).not.toHaveFocus();
    // Closing (Escape) triggers onClose; unmounting the modal restores focus.
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    unmount();
    expect(trigger).toHaveFocus();
    trigger.remove();
  });

  it("dismisses when the backdrop is clicked", () => {
    const onClose = vi.fn();
    render(<EventModal eventId={null} onClose={onClose} />);
    fireEvent.click(screen.getByTestId("modal-backdrop"));
    expect(onClose).toHaveBeenCalled();
  });

  it("does not dismiss when the dialog body is clicked", () => {
    const onClose = vi.fn();
    render(<EventModal eventId={null} onClose={onClose} />);
    fireEvent.click(screen.getByRole("dialog"));
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("EventModal busy state", () => {
  it("shows a 'Saving…' label and aria-busy on the submit button while pending", () => {
    createMut.isPending = true;
    render(<EventModal eventId={null} onClose={() => {}} />);
    const save = screen.getByRole("button", { name: /saving…/i });
    expect(save).toHaveAttribute("aria-busy", "true");
    createMut.isPending = false;
  });
});

describe("EventModal (edit mode) actuals", () => {
  const renderEdit = () =>
    render(<EventModal eventId="e1" occurrenceStart={EDIT_OCCURRENCE} onClose={() => {}} />);

  it("shows the clicked occurrence's actuals and their variance", () => {
    renderEdit();
    expect(screen.getByText(/actuals for .*log what it really cost/i)).toBeInTheDocument();
    const actualEnergy = screen.getByLabelText(/actual energy/i) as HTMLInputElement;
    expect(actualEnergy.value).toBe("8.00");
    // Variance: actual 8 vs est 5 => +3.0
    expect(screen.getByText(/\+3\.0/)).toBeInTheDocument();
  });

  it("logs changed actuals on the clicked occurrence before saving the event", async () => {
    setActualsMut.mutateAsync.mockClear();
    updateMut.mutateAsync.mockClear();
    renderEdit();
    fireEvent.change(screen.getByLabelText(/actual energy/i), { target: { value: "6" } });
    fireEvent.change(screen.getByLabelText(/actual money/i), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());

    expect(setActualsMut.mutateAsync).toHaveBeenCalledWith({
      id: "e1",
      occurrenceStart: EDIT_OCCURRENCE,
      actuals: [
        { resource_key: "energy", actual_amount: "6" },
        { resource_key: "money", actual_amount: "20" },
      ],
    });
    expect(setActualsMut.mutateAsync.mock.invocationCallOrder[0]).toBeLessThan(
      updateMut.mutateAsync.mock.invocationCallOrder[0]
    );
    // The event itself carries estimates only.
    const { costs } = updateMut.mutateAsync.mock.calls[0][0].input;
    expect(costs).toEqual([{ resource_key: "energy", estimated_amount: "5.00" }]);
  });

  it("clears an emptied actual and leaves unchanged actuals alone", async () => {
    setActualsMut.mutateAsync.mockClear();
    updateMut.mutateAsync.mockClear();
    renderEdit();
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());
    expect(setActualsMut.mutateAsync).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/actual energy/i), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(setActualsMut.mutateAsync).toHaveBeenCalled());
    expect(setActualsMut.mutateAsync.mock.calls[0][0].actuals).toEqual([]);
  });

  it("has no actuals section without an occurrence to log them on", () => {
    render(<EventModal eventId="e1" onClose={() => {}} />);
    expect(screen.queryByText(/log what it really cost/i)).not.toBeInTheDocument();
  });
});

describe("EventModal delete confirmation", () => {
  it("does not delete until the confirmation is confirmed", () => {
    deleteMut.mutateAsync.mockClear();
    render(<EventModal eventId="e1" onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    // Confirm gate shown; nothing deleted yet.
    expect(screen.getByRole("alertdialog", { name: /delete event/i })).toBeInTheDocument();
    expect(deleteMut.mutateAsync).not.toHaveBeenCalled();
    // Cancel aborts (the confirm dialog's own Cancel button).
    const dialog = screen.getByRole("alertdialog", { name: /delete event/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /cancel/i }));
    expect(deleteMut.mutateAsync).not.toHaveBeenCalled();
  });

  it("deletes once confirmed", async () => {
    deleteMut.mutateAsync.mockClear();
    render(<EventModal eventId="e1" onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    fireEvent.click(screen.getByRole("button", { name: /delete event/i }));
    await vi.waitFor(() => expect(deleteMut.mutateAsync).toHaveBeenCalledWith("e1"));
  });
});

describe("EventModal recurrence editing", () => {
  it("composes an RRULE with frequency, interval, and COUNT end", async () => {
    createMut.mutateAsync.mockClear();
    render(<EventModal eventId={null} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Standup" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /repeats/i }));
    fireEvent.change(screen.getByLabelText(/frequency/i), { target: { value: "DAILY" } });
    fireEvent.change(screen.getByLabelText(/every/i), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText(/ends/i), { target: { value: "count" } });
    fireEvent.change(screen.getByLabelText(/number of occurrences/i), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(createMut.mutateAsync).toHaveBeenCalled());
    expect(createMut.mutateAsync.mock.calls[0][0].rrule).toBe("FREQ=DAILY;INTERVAL=2;COUNT=10");
  });

  it("composes a UNTIL end from the picked date", async () => {
    createMut.mutateAsync.mockClear();
    render(<EventModal eventId={null} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Class" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /repeats/i }));
    fireEvent.change(screen.getByLabelText(/ends/i), { target: { value: "until" } });
    fireEvent.change(screen.getByLabelText(/end date/i), { target: { value: "2026-06-30" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(createMut.mutateAsync).toHaveBeenCalled());
    expect(createMut.mutateAsync.mock.calls[0][0].rrule).toMatch(
      /^FREQ=WEEKLY;UNTIL=20260630T\d{6}Z$/
    );
  });

  it("seeds the recurrence controls from an existing rrule", () => {
    eventForId = () => recurringEvent;
    render(<EventModal eventId="r1" onClose={() => {}} />);
    expect(screen.getByRole("checkbox", { name: /repeats/i })).toBeChecked();
    expect((screen.getByLabelText(/frequency/i) as HTMLSelectElement).value).toBe("WEEKLY");
    expect((screen.getByLabelText(/every/i) as HTMLInputElement).value).toBe("2");
    expect((screen.getByLabelText(/number of occurrences/i) as HTMLInputElement).value).toBe("5");
    eventForId = () => editEvent;
  });
});

describe("EventModal single-occurrence cancel (EXDATE)", () => {
  it("cancels one occurrence once confirmed, passing the occurrence start", async () => {
    eventForId = () => recurringEvent;
    cancelOccMut.mutateAsync.mockClear();
    render(
      <EventModal eventId="r1" occurrenceStart="2026-01-19T09:00:00Z" onClose={() => {}} />
    );
    fireEvent.click(screen.getByRole("button", { name: /delete this occurrence/i }));
    // Confirmation gate shown; nothing cancelled yet.
    expect(cancelOccMut.mutateAsync).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /cancel occurrence/i }));
    await vi.waitFor(() =>
      expect(cancelOccMut.mutateAsync).toHaveBeenCalledWith({
        id: "r1",
        occurrenceStart: "2026-01-19T09:00:00Z",
      })
    );
    eventForId = () => editEvent;
  });

  it("hides the occurrence action and documents the limitation without an occurrence start", () => {
    eventForId = () => recurringEvent;
    render(<EventModal eventId="r1" onClose={() => {}} />);
    expect(
      screen.queryByRole("button", { name: /delete this occurrence/i })
    ).not.toBeInTheDocument();
    expect(screen.getByText(/to cancel a single date, open that occurrence/i)).toBeInTheDocument();
    eventForId = () => editEvent;
  });
});
