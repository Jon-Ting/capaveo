"use client";

import { useEffect, useId, useRef, useState } from "react";

import { ApiError } from "../lib/api";
import { ConfirmDialog } from "./ConfirmDialog";
import {
  actualAmount,
  costAmount,
  dateToUtcMidnight,
  isoToLocalDate,
  isoToLocalInput,
  localInputToIso,
} from "../lib/datetime";
import { formatEnergy, formatMoney, trimDecimal } from "../lib/format";
import {
  useCancelOccurrence,
  useCreateEvent,
  useCreateTag,
  useDeleteEvent,
  useEvent,
  useOccurrenceActuals,
  useSetOccurrenceActuals,
  useTags,
  useUpdateEvent,
  type ActualInput,
  type CostInput,
  type EventInput,
} from "../lib/events";
import { composeRrule, parseRrule, type Freq, type RecurrenceEnd } from "../lib/rrule";
import { useBodyScrollLock } from "../lib/scrollLock";
import { browserTimeZone } from "../lib/timezone";

// Energy is a signed per-event score on a fixed scale (restorative is negative), matching
// the backend's CostIn/ActualIn validation. The form shows the range and reference points.
const ENERGY_MIN = -5;
const ENERGY_MAX = 5;

const FREQ_OPTIONS: { label: string; value: Freq }[] = [
  { label: "Daily", value: "DAILY" },
  { label: "Weekly", value: "WEEKLY" },
  { label: "Monthly", value: "MONTHLY" },
  { label: "Yearly", value: "YEARLY" },
];

interface Props {
  eventId: string | null; // null = create mode
  initialStart?: string; // ISO, used when creating from a calendar click/selection
  initialEnd?: string; // ISO end of a dragged selection (timed views)
  initialAllDay?: boolean; // true for a month-view day click / all-day selection
  occurrenceStart?: string; // ISO of the specific occurrence clicked (recurring events)
  onClose: () => void;
}

export function EventModal({
  eventId,
  initialStart,
  initialEnd,
  initialAllDay,
  occurrenceStart,
  onClose,
}: Props) {
  const isEdit = !!eventId;
  // Freeze the page behind the dialog so it can't scroll while the modal is open.
  useBodyScrollLock();
  // Actuals belong to the occurrence that was clicked (a one-off event has just one).
  const canLogActuals = isEdit && !!occurrenceStart;
  const dialogRef = useRef<HTMLDivElement>(null);
  const headingId = useId();
  const { data: existing } = useEvent(eventId);
  const { data: loggedActuals } = useOccurrenceActuals(
    canLogActuals ? eventId : null,
    occurrenceStart
  );
  const { data: tags } = useTags();
  const createEvent = useCreateEvent();
  const updateEvent = useUpdateEvent();
  const deleteEvent = useDeleteEvent();
  const cancelOccurrence = useCancelOccurrence();
  const setActuals = useSetOccurrenceActuals();
  const createTag = useCreateTag();

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [allDay, setAllDay] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [energy, setEnergy] = useState("");
  const [money, setMoney] = useState("");
  const [actualEnergy, setActualEnergy] = useState("");
  const [actualMoney, setActualMoney] = useState("");
  // Structured recurrence: whether it repeats, the frequency, the interval, and
  // when it ends. Composed into an RRULE string on save.
  const [repeats, setRepeats] = useState(false);
  // A rule the structured editor can't represent (e.g. an imported BYDAY rule). Kept
  // verbatim and sent back unchanged until the user replaces it with the simple editor.
  const [customRrule, setCustomRrule] = useState<string | null>(null);
  const [freq, setFreq] = useState<Freq>("WEEKLY");
  const [interval, setInterval] = useState(1);
  const [endType, setEndType] = useState<RecurrenceEnd["type"]>("never");
  const [untilDate, setUntilDate] = useState("");
  const [count, setCount] = useState(1);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [newTagName, setNewTagName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmCancelOcc, setConfirmCancelOcc] = useState(false);
  // Set when a start/rule change can't carry the series' cancelled dates (backend 409):
  // holds the message to show and re-submits with confirmation when the user agrees.
  const [confirmDropEdits, setConfirmDropEdits] = useState<string | null>(null);

  // Seed form: from the existing event (edit) or the clicked slot (create).
  useEffect(() => {
    if (isEdit && existing) {
      setTitle(existing.title);
      setDescription(existing.description ?? "");
      setAllDay(existing.all_day);
      if (existing.all_day) {
        setStart(isoToLocalDate(existing.start_at));
        setEnd(isoToLocalDate(existing.end_at));
      } else {
        setStart(isoToLocalInput(existing.start_at));
        setEnd(isoToLocalInput(existing.end_at));
      }
      setEnergy(trimDecimal(costAmount(existing.costs, "energy")));
      setMoney(trimDecimal(costAmount(existing.costs, "money")));
      const rec = parseRrule(existing.rrule);
      if (rec) {
        setRepeats(true);
        setCustomRrule(null);
        setFreq(rec.freq);
        setInterval(rec.interval);
        setEndType(rec.end.type);
        if (rec.end.type === "until") setUntilDate(rec.end.date);
        if (rec.end.type === "count") setCount(rec.end.count);
      } else if (existing.rrule) {
        // A rule the simple editor can't represent (e.g. "every weekday" from Google).
        setRepeats(true);
        setCustomRrule(existing.rrule);
      } else {
        setRepeats(false);
        setCustomRrule(null);
      }
      setSelectedTags(existing.tags.map((t) => t.id));
    } else if (!isEdit) {
      if (initialAllDay) {
        // A month-view day click / all-day drag: date inputs, no wall time. The
        // selection end is exclusive (next-day midnight), matching the all-day
        // edit path; fall back to a single day when no end was supplied.
        setAllDay(true);
        const startDate = initialStart ? new Date(initialStart) : new Date();
        const endDate = initialEnd
          ? new Date(initialEnd)
          : new Date(startDate.getTime() + 24 * 60 * 60 * 1000);
        setStart(isoToLocalDate(startDate.toISOString()));
        setEnd(isoToLocalDate(endDate.toISOString()));
      } else {
        // A timed drag (week/day view) fills its exact range; a plain new event
        // or a click without an end defaults to a one-hour slot.
        setAllDay(false);
        const base = initialStart ? new Date(initialStart) : new Date();
        const later = initialEnd
          ? new Date(initialEnd)
          : new Date(base.getTime() + 60 * 60 * 1000);
        setStart(isoToLocalInput(base.toISOString()));
        setEnd(isoToLocalInput(later.toISOString()));
      }
    }
  }, [isEdit, existing, initialStart, initialEnd, initialAllDay]);

  // Seed the actuals from the clicked occurrence; other occurrences keep their own.
  useEffect(() => {
    if (!loggedActuals) return;
    setActualEnergy(trimDecimal(actualAmount(loggedActuals.actuals, "energy")));
    setActualMoney(trimDecimal(actualAmount(loggedActuals.actuals, "money")));
  }, [loggedActuals]);

  // Focus management: capture the trigger, autofocus the first field, and
  // restore focus to the trigger when the modal unmounts.
  useEffect(() => {
    const trigger = document.activeElement as HTMLElement | null;
    const dialog = dialogRef.current;
    const firstField = dialog?.querySelector<HTMLElement>(
      'input, select, textarea, button, [tabindex]:not([tabindex="-1"])'
    );
    firstField?.focus();
    return () => {
      trigger?.focus?.();
    };
  }, []);

  // Escape to close; trap Tab within the dialog.
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== "Tab") return;
    const dialog = dialogRef.current;
    if (!dialog) return;
    const focusables = Array.from(
      dialog.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )
    );
    if (focusables.length === 0) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    const active = document.activeElement as HTMLElement | null;
    if (e.shiftKey) {
      if (active === first || !dialog.contains(active)) {
        e.preventDefault();
        last.focus();
      }
    } else if (active === last) {
      e.preventDefault();
      first.focus();
    }
  };

  // Selecting a tag that carries defaults pre-fills an empty energy/money field, mirroring the
  // backend's create-time seeding (the backend still applies defaults on save regardless).
  const prefillFromTag = (id: string) => {
    const tag = (tags ?? []).find((t) => t.id === id);
    if (!tag) return;
    if (tag.default_energy != null && energy.trim() === "") {
      setEnergy(trimDecimal(tag.default_energy));
    }
    if (tag.default_money != null && money.trim() === "") {
      setMoney(trimDecimal(tag.default_money));
    }
  };

  const toggleTag = (id: string) =>
    setSelectedTags((prev) => {
      if (prev.includes(id)) return prev.filter((t) => t !== id);
      prefillFromTag(id);
      return [...prev, id];
    });

  const addTag = async () => {
    if (!newTagName.trim()) return;
    try {
      const tag = await createTag.mutateAsync({ name: newTagName.trim() });
      setSelectedTags((prev) => [...prev, tag.id]);
      setNewTagName("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add tag");
    }
  };

  const currentRrule = (): string | null => {
    if (!repeats) return null;
    // An unrepresentable imported rule is sent back verbatim until the user replaces it.
    if (customRrule) return customRrule;
    let end: RecurrenceEnd = { type: "never" };
    if (endType === "until" && untilDate) end = { type: "until", date: untilDate };
    else if (endType === "count") end = { type: "count", count };
    return composeRrule({ freq, interval: Math.max(1, interval), end });
  };

  // Switch the start/end fields between a wall-clock time and a plain date,
  // converting whatever is already entered so the day is kept.
  const toggleAllDay = (next: boolean) => {
    setAllDay(next);
    setStart((s) => (s ? (next ? s.slice(0, 10) : `${s.slice(0, 10)}T09:00`) : s));
    setEnd((e) => (e ? (next ? e.slice(0, 10) : `${e.slice(0, 10)}T10:00`) : e));
  };

  const buildInput = (): EventInput => {
    const costs: CostInput[] = [];
    if (energy.trim() !== "") costs.push({ resource_key: "energy", estimated_amount: energy });
    if (money.trim() !== "") costs.push({ resource_key: "money", estimated_amount: money });
    return {
      title,
      // Trim to null so clearing the field removes the description rather than storing "".
      description: description.trim() === "" ? null : description,
      all_day: allDay,
      // All-day events store the local midnight of their date; timed events the
      // wall-clock time. Both are read in the browser's zone, which the form also
      // sends as the event's tz on create (an edit keeps the event's own zone).
      start_at: allDay ? dateToUtcMidnight(start) : localInputToIso(start),
      end_at: allDay ? dateToUtcMidnight(end) : localInputToIso(end),
      tz: isEdit ? existing?.tz : browserTimeZone(),
      rrule: currentRrule(),
      costs,
      tag_ids: selectedTags,
    };
  };

  // The occurrence's complete actuals; an empty field clears that resource's actual.
  const buildActuals = (): ActualInput[] => {
    const actuals: ActualInput[] = [];
    if (actualEnergy.trim() !== "") {
      actuals.push({ resource_key: "energy", actual_amount: actualEnergy });
    }
    if (actualMoney.trim() !== "") {
      actuals.push({ resource_key: "money", actual_amount: actualMoney });
    }
    return actuals;
  };

  const savedActuals = loggedActuals?.actuals ?? [];
  // Compare against the trimmed saved values, matching how the inputs are seeded,
  // so re-saving an untouched occurrence doesn't look like a change.
  const actualsChanged =
    actualEnergy !== trimDecimal(actualAmount(savedActuals, "energy")) ||
    actualMoney !== trimDecimal(actualAmount(savedActuals, "money"));

  // Run an edit, optionally confirming that it may drop the series' cancelled dates. A 409
  // means the change can't carry them, so we ask first and retry with dropSeriesEdits.
  const runUpdate = async (id: string, dropSeriesEdits: boolean) => {
    try {
      await updateEvent.mutateAsync({ id, input: buildInput(), dropSeriesEdits });
      onClose();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConfirmDropEdits(err.message);
        return;
      }
      setError(err instanceof ApiError ? err.message : "Could not save event");
    }
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    // Same rule as the backend (end on or after start), with a clearer message.
    if (new Date(end).getTime() < new Date(start).getTime()) {
      setError("End must be after start");
      return;
    }
    if (isEdit && eventId) {
      try {
        // Actuals first, so they land on the occurrence that was clicked. If this save
        // also moves a one-off event, the backend moves its actuals along with it.
        if (occurrenceStart && actualsChanged) {
          await setActuals.mutateAsync({ id: eventId, occurrenceStart, actuals: buildActuals() });
        }
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not save event");
        return;
      }
      await runUpdate(eventId, false);
    } else {
      try {
        await createEvent.mutateAsync(buildInput());
        onClose();
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not save event");
      }
    }
  };

  const confirmRemove = async () => {
    if (!eventId) return;
    setError(null);
    try {
      await deleteEvent.mutateAsync(eventId);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete event");
      setConfirmDelete(false);
    }
  };

  // Cancel a single occurrence of a recurring series by writing an EXDATE.
  const isRecurring = !!existing?.rrule;
  const canCancelOccurrence = isEdit && isRecurring && !!occurrenceStart;

  const confirmCancelOccurrence = async () => {
    if (!eventId || !occurrenceStart) return;
    setError(null);
    try {
      await cancelOccurrence.mutateAsync({ id: eventId, occurrenceStart });
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not cancel this occurrence");
      setConfirmCancelOcc(false);
    }
  };

  // Show estimated-vs-actual delta when both are present, formatted in the
  // resource's units (energy is a signed score; money is currency).
  const variance = (resource: "energy" | "money", est: string, act: string) => {
    if (est.trim() === "" || act.trim() === "") return null;
    const delta = Number(act) - Number(est);
    if (Number.isNaN(delta)) return null;
    const estText = resource === "money" ? formatMoney(Number(est)) : formatEnergy(Number(est));
    const deltaText =
      resource === "money" ? formatMoney(delta) : formatEnergy(delta, { signed: true });
    return (
      <span className="variance">
        vs. est {estText}: {deltaText}
      </span>
    );
  };

  const busy =
    createEvent.isPending ||
    updateEvent.isPending ||
    deleteEvent.isPending ||
    cancelOccurrence.isPending ||
    setActuals.isPending;

  // The clicked occurrence's date in the browser's locale, e.g. "Mon, 9 Nov 2026".
  const occurrenceLabel = occurrenceStart
    ? new Date(occurrenceStart).toLocaleDateString(undefined, {
        weekday: "short",
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "";

  return (
    <div
      className="modal-backdrop"
      data-testid="modal-backdrop"
      onClick={() => {
        // Click-to-dismiss, but don't close mid-mutation.
        if (!busy) onClose();
      }}
    >
      <div
        className="modal card"
        role="dialog"
        aria-modal="true"
        aria-labelledby={headingId}
        ref={dialogRef}
        onKeyDown={onKeyDown}
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id={headingId} style={{ marginTop: 0 }}>
          {isEdit ? "Edit event" : "New event"}
        </h3>
        {/* Any edit to a field clears a stale error (change events bubble to the form). */}
        <form onSubmit={save} onChange={() => setError(null)}>
          <div className="modal-body-scroll">
          <label htmlFor="title">Title</label>
          <input id="title" value={title} onChange={(e) => setTitle(e.target.value)} required />

          <label htmlFor="description">Description</label>
          <textarea
            id="description"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />

          <label className="inline-label">
            <input
              type="checkbox"
              checked={allDay}
              onChange={(e) => toggleAllDay(e.target.checked)}
            />
            All day
          </label>

          <div className="row">
            <div>
              <label htmlFor="start">Start</label>
              <input
                id="start"
                type={allDay ? "date" : "datetime-local"}
                value={start}
                onChange={(e) => setStart(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="end">End</label>
              <input
                id="end"
                type={allDay ? "date" : "datetime-local"}
                value={end}
                onChange={(e) => setEnd(e.target.value)}
                required
              />
            </div>
          </div>

          <div className="row">
            <div>
              <label htmlFor="energy">Energy (−5 to +5)</label>
              <input
                id="energy"
                type="number"
                min={ENERGY_MIN}
                max={ENERGY_MAX}
                step="0.5"
                value={energy}
                onChange={(e) => setEnergy(e.target.value)}
                placeholder="e.g. 3 or -2"
                aria-describedby="energy-scale"
              />
              <p id="energy-scale" className="hint">
                −5 very restorative · 0 neutral · +5 very draining
              </p>
            </div>
            <div>
              <label htmlFor="money">Money</label>
              <input
                id="money"
                type="number"
                step="any"
                min="0"
                value={money}
                onChange={(e) => setMoney(e.target.value)}
                placeholder="e.g. 50"
              />
            </div>
          </div>

          <fieldset className="recurrence">
            <legend>Repeat</legend>
            <label className="inline-label">
              <input
                type="checkbox"
                checked={repeats}
                onChange={(e) => {
                  setRepeats(e.target.checked);
                  // Turning repeat off drops any imported custom rule too.
                  if (!e.target.checked) setCustomRrule(null);
                }}
              />
              Repeats
            </label>

            {repeats && customRrule && (
              <div className="custom-rrule">
                <p className="hint">
                  Custom repeat (from Google): <code>{customRrule}</code>. It's kept as-is unless
                  you switch to the simple editor.
                </p>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => setCustomRrule(null)}
                >
                  Use the simple editor
                </button>
              </div>
            )}

            {repeats && !customRrule && (
              <>
                <div className="row">
                  <div>
                    <label htmlFor="rrule-freq">Frequency</label>
                    <select
                      id="rrule-freq"
                      value={freq}
                      onChange={(e) => setFreq(e.target.value as Freq)}
                    >
                      {FREQ_OPTIONS.map((f) => (
                        <option key={f.value} value={f.value}>
                          {f.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="rrule-interval">Every</label>
                    <input
                      id="rrule-interval"
                      type="number"
                      min="1"
                      step="1"
                      value={interval}
                      onChange={(e) => setInterval(Math.max(1, Number(e.target.value) || 1))}
                    />
                  </div>
                </div>

                <label htmlFor="rrule-end">Ends</label>
                <select
                  id="rrule-end"
                  value={endType}
                  onChange={(e) => setEndType(e.target.value as RecurrenceEnd["type"])}
                >
                  <option value="never">Never</option>
                  <option value="until">On date</option>
                  <option value="count">After N occurrences</option>
                </select>

                {endType === "until" && (
                  <>
                    <label htmlFor="rrule-until">End date</label>
                    <input
                      id="rrule-until"
                      type="date"
                      value={untilDate}
                      onChange={(e) => setUntilDate(e.target.value)}
                    />
                  </>
                )}

                {endType === "count" && (
                  <>
                    <label htmlFor="rrule-count">Number of occurrences</label>
                    <input
                      id="rrule-count"
                      type="number"
                      min="1"
                      step="1"
                      value={count}
                      onChange={(e) => setCount(Math.max(1, Number(e.target.value) || 1))}
                    />
                  </>
                )}
              </>
            )}
            {isEdit && isRecurring && (
              <p className="hint">
                {occurrenceStart && `You opened ${occurrenceLabel}. `}
                Editing here changes the whole series. To cancel a single date, use
                &ldquo;Remove this date&rdquo; below.
              </p>
            )}
          </fieldset>

          {canLogActuals && (
            <fieldset className="actuals">
              <legend>Actuals for {occurrenceLabel} (optional — log what it really cost)</legend>
              <div className="row">
                <div>
                  <label htmlFor="actual-energy">Actual energy (−5 to +5)</label>
                  <input
                    id="actual-energy"
                    type="number"
                    min={ENERGY_MIN}
                    max={ENERGY_MAX}
                    step="0.5"
                    value={actualEnergy}
                    onChange={(e) => setActualEnergy(e.target.value)}
                  />
                  {variance("energy", energy, actualEnergy)}
                </div>
                <div>
                  <label htmlFor="actual-money">Actual money</label>
                  <input
                    id="actual-money"
                    type="number"
                    step="any"
                    min="0"
                    value={actualMoney}
                    onChange={(e) => setActualMoney(e.target.value)}
                  />
                  {variance("money", money, actualMoney)}
                </div>
              </div>
            </fieldset>
          )}

          <label>Tags</label>
          <div className="tag-list">
            {(tags ?? []).map((t) => (
              <button
                type="button"
                key={t.id}
                className={selectedTags.includes(t.id) ? "tag-chip selected" : "tag-chip"}
                aria-pressed={selectedTags.includes(t.id)}
                onClick={() => toggleTag(t.id)}
                style={{ borderColor: t.color }}
              >
                {t.name}
              </button>
            ))}
          </div>
          <div className="row" style={{ marginTop: "0.5rem" }}>
            <input
              placeholder="New tag name"
              value={newTagName}
              onChange={(e) => setNewTagName(e.target.value)}
            />
            <button type="button" className="secondary" onClick={addTag}>
              Add tag
            </button>
          </div>
          <p className="hint">
            Adding a tag creates it right away as a global tag and selects it here. It stays even
            if you cancel this event. Set its color or mark it as a people tag in the Tags panel.
          </p>

          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          </div>

          <div className="modal-actions">
            {isEdit && (
              <button
                type="button"
                className="danger"
                onClick={() => setConfirmDelete(true)}
                disabled={busy}
              >
                {isRecurring ? "Delete series" : "Delete"}
              </button>
            )}
            {canCancelOccurrence && (
              <button
                type="button"
                className="secondary"
                onClick={() => setConfirmCancelOcc(true)}
                disabled={busy}
              >
                Remove this date
              </button>
            )}
            <div style={{ flex: 1 }} />
            <button type="button" className="secondary" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button type="submit" disabled={busy} aria-busy={busy}>
              {busy ? "Saving…" : "Save"}
            </button>
          </div>
        </form>
      </div>
      {confirmDelete && (
        <ConfirmDialog
          title="Delete event?"
          message={
            <p style={{ margin: 0 }}>
              {existing?.rrule
                ? "This deletes the entire recurring series, not just one occurrence. This can't be undone."
                : "This deletes the event. This can't be undone."}
            </p>
          }
          confirmLabel="Delete event"
          busy={deleteEvent.isPending}
          onConfirm={confirmRemove}
          onCancel={() => setConfirmDelete(false)}
        />
      )}
      {confirmDropEdits && eventId && (
        <ConfirmDialog
          title="Drop this series' removed dates?"
          message={
            <p style={{ margin: 0 }}>
              {confirmDropEdits}. Its previously removed dates will come back. Save anyway?
            </p>
          }
          confirmLabel="Save and drop them"
          cancelLabel="Keep editing"
          busy={updateEvent.isPending}
          onConfirm={() => {
            setConfirmDropEdits(null);
            void runUpdate(eventId, true);
          }}
          onCancel={() => setConfirmDropEdits(null)}
        />
      )}
      {confirmCancelOcc && (
        <ConfirmDialog
          title="Remove this date?"
          message={
            <p style={{ margin: 0 }}>
              This removes only {occurrenceLabel || "this date"} from the series. The rest of the
              series is kept.
            </p>
          }
          confirmLabel="Remove this date"
          cancelLabel="Keep it"
          busy={cancelOccurrence.isPending}
          onConfirm={confirmCancelOccurrence}
          onCancel={() => setConfirmCancelOcc(false)}
        />
      )}
    </div>
  );
}
