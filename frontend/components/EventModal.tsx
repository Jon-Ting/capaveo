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
import { formatEnergy, formatMoney } from "../lib/format";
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
import { browserTimeZone } from "../lib/timezone";

const FREQ_OPTIONS: { label: string; value: Freq }[] = [
  { label: "Daily", value: "DAILY" },
  { label: "Weekly", value: "WEEKLY" },
  { label: "Monthly", value: "MONTHLY" },
  { label: "Yearly", value: "YEARLY" },
];

interface Props {
  eventId: string | null; // null = create mode
  initialStart?: string; // ISO, used when creating from a calendar click
  occurrenceStart?: string; // ISO of the specific occurrence clicked (recurring events)
  onClose: () => void;
}

export function EventModal({ eventId, initialStart, occurrenceStart, onClose }: Props) {
  const isEdit = !!eventId;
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

  // Seed form: from the existing event (edit) or the clicked slot (create).
  useEffect(() => {
    if (isEdit && existing) {
      setTitle(existing.title);
      setAllDay(existing.all_day);
      if (existing.all_day) {
        setStart(isoToLocalDate(existing.start_at));
        setEnd(isoToLocalDate(existing.end_at));
      } else {
        setStart(isoToLocalInput(existing.start_at));
        setEnd(isoToLocalInput(existing.end_at));
      }
      setEnergy(costAmount(existing.costs, "energy"));
      setMoney(costAmount(existing.costs, "money"));
      const rec = parseRrule(existing.rrule);
      if (rec) {
        setRepeats(true);
        setFreq(rec.freq);
        setInterval(rec.interval);
        setEndType(rec.end.type);
        if (rec.end.type === "until") setUntilDate(rec.end.date);
        if (rec.end.type === "count") setCount(rec.end.count);
      } else {
        setRepeats(false);
      }
      setSelectedTags(existing.tags.map((t) => t.id));
    } else if (!isEdit) {
      const base = initialStart ? new Date(initialStart) : new Date();
      const later = new Date(base.getTime() + 60 * 60 * 1000);
      setStart(isoToLocalInput(base.toISOString()));
      setEnd(isoToLocalInput(later.toISOString()));
    }
  }, [isEdit, existing, initialStart]);

  // Seed the actuals from the clicked occurrence; other occurrences keep their own.
  useEffect(() => {
    if (!loggedActuals) return;
    setActualEnergy(actualAmount(loggedActuals.actuals, "energy"));
    setActualMoney(actualAmount(loggedActuals.actuals, "money"));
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

  const toggleTag = (id: string) =>
    setSelectedTags((prev) =>
      prev.includes(id) ? prev.filter((t) => t !== id) : [...prev, id]
    );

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
  const actualsChanged =
    actualEnergy !== actualAmount(savedActuals, "energy") ||
    actualMoney !== actualAmount(savedActuals, "money");

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    // Same rule as the backend (end on or after start), with a clearer message.
    if (new Date(end).getTime() < new Date(start).getTime()) {
      setError("End must be after start");
      return;
    }
    try {
      if (isEdit && eventId) {
        // Actuals first, so they land on the occurrence that was clicked. If this save
        // also moves a one-off event, the backend moves its actuals along with it.
        if (occurrenceStart && actualsChanged) {
          await setActuals.mutateAsync({ id: eventId, occurrenceStart, actuals: buildActuals() });
        }
        await updateEvent.mutateAsync({ id: eventId, input: buildInput() });
      } else {
        await createEvent.mutateAsync(buildInput());
      }
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save event");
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
          <label htmlFor="title">Title</label>
          <input id="title" value={title} onChange={(e) => setTitle(e.target.value)} required />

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
              <label htmlFor="energy">Energy (can be negative)</label>
              <input
                id="energy"
                type="number"
                step="any"
                value={energy}
                onChange={(e) => setEnergy(e.target.value)}
                placeholder="e.g. 5 or -3"
              />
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
                onChange={(e) => setRepeats(e.target.checked)}
              />
              Repeats
            </label>

            {repeats && (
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
            {isEdit && isRecurring && !occurrenceStart && (
              <p className="hint">
                Editing here changes the whole series. To cancel a single date, open that
                occurrence from the calendar.
              </p>
            )}
          </fieldset>

          {canLogActuals && (
            <fieldset className="actuals">
              <legend>Actuals for {occurrenceLabel} (optional — log what it really cost)</legend>
              <div className="row">
                <div>
                  <label htmlFor="actual-energy">Actual energy</label>
                  <input
                    id="actual-energy"
                    type="number"
                    step="any"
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
                Delete this occurrence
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
      {confirmCancelOcc && (
        <ConfirmDialog
          title="Cancel this occurrence?"
          message={
            <p style={{ margin: 0 }}>
              This cancels only the occurrence on{" "}
              {occurrenceStart ? new Date(occurrenceStart).toLocaleString() : "this date"}. The
              rest of the series is kept.
            </p>
          }
          confirmLabel="Cancel occurrence"
          busy={cancelOccurrence.isPending}
          onConfirm={confirmCancelOccurrence}
          onCancel={() => setConfirmCancelOcc(false)}
        />
      )}
    </div>
  );
}
