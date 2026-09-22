"use client";

import { useEffect, useState } from "react";

import { ApiError } from "../lib/api";
import { actualAmount, costAmount, isoToLocalInput, localInputToIso } from "../lib/datetime";
import {
  useCreateEvent,
  useCreateTag,
  useDeleteEvent,
  useEvent,
  useTags,
  useUpdateEvent,
  type CostInput,
  type EventInput,
} from "../lib/events";

// Recurrence presets keep the UI simple; power users could type raw RRULE later.
const RRULE_PRESETS: { label: string; value: string | null }[] = [
  { label: "Does not repeat", value: null },
  { label: "Daily", value: "FREQ=DAILY" },
  { label: "Weekly", value: "FREQ=WEEKLY" },
  { label: "Monthly", value: "FREQ=MONTHLY" },
  { label: "Yearly", value: "FREQ=YEARLY" },
];

interface Props {
  eventId: string | null; // null = create mode
  initialStart?: string; // ISO, used when creating from a calendar click
  onClose: () => void;
}

export function EventModal({ eventId, initialStart, onClose }: Props) {
  const isEdit = !!eventId;
  const { data: existing } = useEvent(eventId);
  const { data: tags } = useTags();
  const createEvent = useCreateEvent();
  const updateEvent = useUpdateEvent();
  const deleteEvent = useDeleteEvent();
  const createTag = useCreateTag();

  const [title, setTitle] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [energy, setEnergy] = useState("");
  const [money, setMoney] = useState("");
  const [actualEnergy, setActualEnergy] = useState("");
  const [actualMoney, setActualMoney] = useState("");
  const [rrule, setRrule] = useState<string | null>(null);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [newTagName, setNewTagName] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Seed form: from the existing event (edit) or the clicked slot (create).
  useEffect(() => {
    if (isEdit && existing) {
      setTitle(existing.title);
      setStart(isoToLocalInput(existing.start_at));
      setEnd(isoToLocalInput(existing.end_at));
      setEnergy(costAmount(existing.costs, "energy"));
      setMoney(costAmount(existing.costs, "money"));
      setActualEnergy(actualAmount(existing.costs, "energy"));
      setActualMoney(actualAmount(existing.costs, "money"));
      setRrule(existing.rrule);
      setSelectedTags(existing.tags.map((t) => t.id));
    } else if (!isEdit) {
      const base = initialStart ? new Date(initialStart) : new Date();
      const later = new Date(base.getTime() + 60 * 60 * 1000);
      setStart(isoToLocalInput(base.toISOString()));
      setEnd(isoToLocalInput(later.toISOString()));
    }
  }, [isEdit, existing, initialStart]);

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

  const buildInput = (): EventInput => {
    const costs: CostInput[] = [];
    if (energy.trim() !== "") {
      costs.push({
        resource_key: "energy",
        estimated_amount: energy,
        ...(actualEnergy.trim() !== "" ? { actual_amount: actualEnergy } : {}),
      });
    }
    if (money.trim() !== "") {
      costs.push({
        resource_key: "money",
        estimated_amount: money,
        ...(actualMoney.trim() !== "" ? { actual_amount: actualMoney } : {}),
      });
    }
    return {
      title,
      start_at: localInputToIso(start),
      end_at: localInputToIso(end),
      rrule,
      costs,
      tag_ids: selectedTags,
    };
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      if (isEdit && eventId) {
        await updateEvent.mutateAsync({ id: eventId, input: buildInput() });
      } else {
        await createEvent.mutateAsync(buildInput());
      }
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save event");
    }
  };

  const remove = async () => {
    if (!eventId) return;
    setError(null);
    try {
      await deleteEvent.mutateAsync(eventId);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete event");
    }
  };

  // Show estimated-vs-actual delta when both are present.
  const variance = (est: string, act: string) => {
    if (est.trim() === "" || act.trim() === "") return null;
    const delta = Number(act) - Number(est);
    if (Number.isNaN(delta)) return null;
    const sign = delta > 0 ? "+" : "";
    return (
      <span className="variance">
        vs. est {est}: {sign}
        {delta.toFixed(1)}
      </span>
    );
  };

  const busy = createEvent.isPending || updateEvent.isPending || deleteEvent.isPending;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Event editor">
      <div className="modal card">
        <h3 style={{ marginTop: 0 }}>{isEdit ? "Edit event" : "New event"}</h3>
        <form onSubmit={save}>
          <label htmlFor="title">Title</label>
          <input id="title" value={title} onChange={(e) => setTitle(e.target.value)} required />

          <div className="row">
            <div>
              <label htmlFor="start">Start</label>
              <input
                id="start"
                type="datetime-local"
                value={start}
                onChange={(e) => setStart(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="end">End</label>
              <input
                id="end"
                type="datetime-local"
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

          <label htmlFor="rrule">Repeat</label>
          <select
            id="rrule"
            value={rrule ?? ""}
            onChange={(e) => setRrule(e.target.value === "" ? null : e.target.value)}
          >
            {RRULE_PRESETS.map((p) => (
              <option key={p.label} value={p.value ?? ""}>
                {p.label}
              </option>
            ))}
          </select>

          {isEdit && (
            <fieldset className="actuals">
              <legend>Actuals (optional — log what it really cost)</legend>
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
                  {variance(energy, actualEnergy)}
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
                  {variance(money, actualMoney)}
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

          {error && <p className="error">{error}</p>}

          <div className="modal-actions">
            {isEdit && (
              <button type="button" className="danger" onClick={remove} disabled={busy}>
                Delete
              </button>
            )}
            <div style={{ flex: 1 }} />
            <button type="button" className="secondary" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button type="submit" disabled={busy}>
              {busy ? "…" : "Save"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
