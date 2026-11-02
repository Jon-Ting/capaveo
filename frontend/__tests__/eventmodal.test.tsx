import { render, screen, fireEvent, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "../lib/api";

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
      // On the fixed -5..+5 energy scale (D2); 4 vs the estimate of 5.
      actuals: id === "e1" ? [{ resource_key: "energy", actual_amount: "4.00" }] : [],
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

// An imported "every weekday" rule the simple editor can't represent, with a description.
const weekdayEvent = {
  ...editEvent,
  id: "w1",
  title: "Daily standup",
  description: "From the engineering calendar",
  rrule: "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
};

let eventForId: (id: string) => Record<string, unknown> = () => editEvent;

vi.mock("../lib/events", () => ({
  useEvent: (id: string | null) => ({ data: id ? eventForId(id) : undefined }),
  useOccurrenceActuals: (id: string | null, occurrenceStart?: string) => ({
    data: id && occurrenceStart ? actualsFor(id, occurrenceStart) : undefined,
  }),
  useTags: () => ({
    data: [
      {
        id: "t1",
        name: "Family",
        color: "#888888",
        kind: "people",
        default_energy: null,
        default_money: null,
      },
      {
        id: "t2",
        name: "Gym",
        color: "#4477aa",
        kind: "general",
        default_energy: "-2",
        default_money: "15",
      },
    ],
  }),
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

// A stable object (not a per-call factory) so the modal's seeding effect, which
// depends on the event object, doesn't re-run every render.
const integerEnergyEvent = {
  ...editEvent,
  id: "n1",
  costs: [{ resource_key: "energy", estimated_amount: "2.00" }],
};

describe("EventModal estimate display", () => {
  it("seeds an integer energy estimate as '2', not '2.00'", () => {
    eventForId = () => integerEnergyEvent;
    render(<EventModal eventId="n1" onClose={() => {}} />);
    const energy = screen.getByLabelText(/energy/i) as HTMLInputElement;
    expect(energy.value).toBe("2");
    eventForId = () => editEvent;
  });
});

describe("EventModal energy scale (D2)", () => {
  it("bounds the energy estimate input to the -5..+5 scale and shows reference points", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const energy = screen.getByLabelText(/^energy/i) as HTMLInputElement;
    expect(energy.min).toBe("-5");
    expect(energy.max).toBe("5");
    // A short legend names the ends of the scale.
    const legend = screen.getByText(/very restorative.*very draining/i);
    expect(legend).toBeInTheDocument();
    expect(energy.getAttribute("aria-describedby")).toBe(legend.id);
  });

  it("bounds the actual-energy input to the same -5..+5 scale", () => {
    render(<EventModal eventId="e1" occurrenceStart={EDIT_OCCURRENCE} onClose={() => {}} />);
    const actualEnergy = screen.getByLabelText(/actual energy/i) as HTMLInputElement;
    expect(actualEnergy.min).toBe("-5");
    expect(actualEnergy.max).toBe("5");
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

describe("EventModal pre-filled selection (create mode)", () => {
  it("pre-fills a timed drag with its exact start and end as wall-clock inputs", () => {
    const start = new Date("2026-11-04T13:00:00").toISOString();
    const end = new Date("2026-11-04T15:30:00").toISOString();
    render(
      <EventModal eventId={null} initialStart={start} initialEnd={end} onClose={() => {}} />
    );
    expect(screen.getByRole("checkbox", { name: /all day/i })).not.toBeChecked();
    const startInput = screen.getByLabelText(/^start$/i) as HTMLInputElement;
    const endInput = screen.getByLabelText(/^end$/i) as HTMLInputElement;
    expect(startInput.type).toBe("datetime-local");
    expect(startInput.value).toBe("2026-11-04T13:00");
    expect(endInput.value).toBe("2026-11-04T15:30");
  });

  it("defaults a one-hour slot when a timed selection has no end", () => {
    const start = new Date("2026-11-04T13:00:00").toISOString();
    render(<EventModal eventId={null} initialStart={start} onClose={() => {}} />);
    const endInput = screen.getByLabelText(/^end$/i) as HTMLInputElement;
    expect(endInput.value).toBe("2026-11-04T14:00");
  });

  it("pre-fills an all-day selection as date inputs (month-view day click)", () => {
    // FullCalendar's all-day selection end is exclusive: a single-day click on
    // the 4th spans [4th, 5th).
    const start = new Date("2026-11-04T00:00:00").toISOString();
    const end = new Date("2026-11-05T00:00:00").toISOString();
    render(
      <EventModal
        eventId={null}
        initialStart={start}
        initialEnd={end}
        initialAllDay
        onClose={() => {}}
      />
    );
    expect(screen.getByRole("checkbox", { name: /all day/i })).toBeChecked();
    const startInput = screen.getByLabelText(/^start$/i) as HTMLInputElement;
    const endInput = screen.getByLabelText(/^end$/i) as HTMLInputElement;
    expect(startInput.type).toBe("date");
    expect(startInput.value).toBe("2026-11-04");
    expect(endInput.value).toBe("2026-11-05");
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

describe("EventModal tag defaults pre-fill (5.2)", () => {
  it("pre-fills empty energy/money from a selected tag's defaults", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const energy = screen.getByLabelText(/^energy/i) as HTMLInputElement;
    const money = screen.getByLabelText(/^money$/i) as HTMLInputElement;
    expect(energy.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Gym" }));
    expect(energy.value).toBe("-2");
    expect(money.value).toBe("15");
  });

  it("does not overwrite an estimate the user already entered", () => {
    render(<EventModal eventId={null} onClose={() => {}} />);
    const energy = screen.getByLabelText(/^energy/i) as HTMLInputElement;
    fireEvent.change(energy, { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Gym" }));
    // User's energy stays; money (empty) is still seeded.
    expect(energy.value).toBe("4");
    expect((screen.getByLabelText(/^money$/i) as HTMLInputElement).value).toBe("15");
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
    // Trimmed for display: "4.00" shows as "4" (numerically unchanged).
    expect(actualEnergy.value).toBe("4");
    // Variance: actual 4 vs est 5 => -1.0
    expect(screen.getByText(/-1\.0/)).toBeInTheDocument();
  });

  it("logs changed actuals on the clicked occurrence before saving the event", async () => {
    setActualsMut.mutateAsync.mockClear();
    updateMut.mutateAsync.mockClear();
    renderEdit();
    fireEvent.change(screen.getByLabelText(/actual energy/i), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText(/actual money/i), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());

    expect(setActualsMut.mutateAsync).toHaveBeenCalledWith({
      id: "e1",
      occurrenceStart: EDIT_OCCURRENCE,
      actuals: [
        { resource_key: "energy", actual_amount: "3" },
        { resource_key: "money", actual_amount: "20" },
      ],
    });
    expect(setActualsMut.mutateAsync.mock.invocationCallOrder[0]).toBeLessThan(
      updateMut.mutateAsync.mock.invocationCallOrder[0]
    );
    // The event itself carries estimates only. Seeded "5.00" is trimmed to "5"
    // for the input (so an integer estimate doesn't show as "5.00"); it's
    // numerically unchanged.
    const { costs } = updateMut.mutateAsync.mock.calls[0][0].input;
    expect(costs).toEqual([{ resource_key: "energy", estimated_amount: "5" }]);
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
    fireEvent.click(screen.getByRole("button", { name: /remove this date/i }));
    // Confirmation gate shown; nothing cancelled yet. One verb throughout: "Remove this date".
    expect(cancelOccMut.mutateAsync).not.toHaveBeenCalled();
    const dialog = screen.getByRole("alertdialog");
    expect(within(dialog).getByRole("heading", { name: /remove this date\?/i })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: /keep it/i })).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /remove this date/i }));
    await vi.waitFor(() =>
      expect(cancelOccMut.mutateAsync).toHaveBeenCalledWith({
        id: "r1",
        occurrenceStart: "2026-01-19T09:00:00Z",
      })
    );
    eventForId = () => editEvent;
  });

  it("names the opened occurrence and still shows the series note when one is opened", () => {
    eventForId = () => recurringEvent;
    render(
      <EventModal eventId="r1" occurrenceStart="2026-01-19T09:00:00Z" onClose={() => {}} />
    );
    // The series note is shown on the occurrence path too (not hidden), and names the date.
    expect(screen.getByText(/you opened/i)).toBeInTheDocument();
    expect(screen.getByText(/editing here changes the whole series/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /remove this date/i })).toBeInTheDocument();
    eventForId = () => editEvent;
  });

  it("hides the occurrence action but still shows the series note without an occurrence start", () => {
    eventForId = () => recurringEvent;
    render(<EventModal eventId="r1" onClose={() => {}} />);
    expect(
      screen.queryByRole("button", { name: /remove this date/i })
    ).not.toBeInTheDocument();
    expect(screen.getByText(/editing here changes the whole series/i)).toBeInTheDocument();
    eventForId = () => editEvent;
  });
});

describe("EventModal series-edit confirmation (3.5)", () => {
  it("asks before dropping removed dates when the backend returns 409, then retries confirmed", async () => {
    eventForId = () => recurringEvent;
    updateMut.mutateAsync.mockReset();
    // First save: the backend can't carry the cancelled dates (409). Second: confirmed.
    updateMut.mutateAsync
      .mockRejectedValueOnce(new ApiError(409, "Changing the repeat rule would drop cancelled dates"))
      .mockResolvedValueOnce({});
    const onClose = vi.fn();
    render(<EventModal eventId="r1" onClose={onClose} />);

    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Renamed" } });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));

    // The confirm dialog appears; the modal didn't close.
    await vi.waitFor(() =>
      expect(screen.getByRole("heading", { name: /drop this series/i })).toBeInTheDocument()
    );
    expect(onClose).not.toHaveBeenCalled();
    expect(updateMut.mutateAsync).toHaveBeenCalledTimes(1);
    expect(updateMut.mutateAsync.mock.calls[0][0].dropSeriesEdits).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: /save and drop them/i }));
    await vi.waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(updateMut.mutateAsync).toHaveBeenCalledTimes(2);
    expect(updateMut.mutateAsync.mock.calls[1][0].dropSeriesEdits).toBe(true);

    updateMut.mutateAsync.mockReset();
    updateMut.mutateAsync.mockResolvedValue({});
    eventForId = () => editEvent;
  });
});

describe("EventModal keeps fields it doesn't edit", () => {
  it("round-trips a description, sending the edited text", async () => {
    eventForId = () => weekdayEvent;
    updateMut.mutateAsync.mockClear();
    render(<EventModal eventId="w1" onClose={() => {}} />);
    const desc = screen.getByLabelText(/description/i) as HTMLTextAreaElement;
    expect(desc.value).toBe("From the engineering calendar");
    fireEvent.change(desc, { target: { value: "Updated note" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());
    expect(updateMut.mutateAsync.mock.calls[0][0].input.description).toBe("Updated note");
    eventForId = () => editEvent;
  });

  it("shows a BYDAY rule as a custom repeat and sends it back unchanged on a title edit", async () => {
    eventForId = () => weekdayEvent;
    updateMut.mutateAsync.mockClear();
    render(<EventModal eventId="w1" onClose={() => {}} />);
    // Repeats is on, shown as the kept custom rule, not the simple editor.
    expect(screen.getByRole("checkbox", { name: /repeats/i })).toBeChecked();
    expect(screen.getByText(/custom repeat \(from google\)/i)).toBeInTheDocument();
    expect(screen.getByText("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR")).toBeInTheDocument();
    expect(screen.queryByLabelText(/frequency/i)).not.toBeInTheDocument();

    // Editing only the title still sends the original rrule and the kept description.
    fireEvent.change(screen.getByLabelText(/title/i), { target: { value: "Renamed standup" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());
    const { input } = updateMut.mutateAsync.mock.calls[0][0];
    expect(input.title).toBe("Renamed standup");
    expect(input.rrule).toBe("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR");
    expect(input.description).toBe("From the engineering calendar");
    eventForId = () => editEvent;
  });

  it("lets the user replace a custom rule with the simple editor", async () => {
    eventForId = () => weekdayEvent;
    updateMut.mutateAsync.mockClear();
    render(<EventModal eventId="w1" onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /use the simple editor/i }));
    // The structured controls appear and compose a plain rule on save.
    expect(screen.getByLabelText(/frequency/i)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/frequency/i), { target: { value: "DAILY" } });
    fireEvent.click(screen.getByRole("button", { name: /save/i }));
    await vi.waitFor(() => expect(updateMut.mutateAsync).toHaveBeenCalled());
    expect(updateMut.mutateAsync.mock.calls[0][0].input.rrule).toBe("FREQ=DAILY");
    eventForId = () => editEvent;
  });
});
