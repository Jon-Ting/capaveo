"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useBudgets } from "../lib/budgets";
import { useCreateTag, useDeleteTag, useTags, useUpdateTag, type TagInput } from "../lib/events";
import type { Tag } from "../lib/types";
import { ConfirmDialog } from "./ConfirmDialog";
import { QueryError } from "./QueryState";

export function TagManager() {
  const { data: tags, isError: tagsError, refetch: refetchTags } = useTags();
  const { data: budgets } = useBudgets();
  const createTag = useCreateTag();
  const updateTag = useUpdateTag();
  const deleteTag = useDeleteTag();

  const [name, setName] = useState("");
  const [kind, setKind] = useState("general");
  const [newEnergy, setNewEnergy] = useState("");
  const [newMoney, setNewMoney] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Tag | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await createTag.mutateAsync({
        name: name.trim(),
        kind,
        default_energy: newEnergy.trim() === "" ? null : newEnergy,
        default_money: newMoney.trim() === "" ? null : newMoney,
      });
      setName("");
      setNewEnergy("");
      setNewMoney("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add tag");
    }
  };

  // A full-replace PUT: carry the tag's current defaults so an unrelated edit (kind, colour,
  // rename) doesn't clear them. `patch` overrides only what changed.
  const saveTag = async (t: Tag, patch: Partial<TagInput>) => {
    setError(null);
    try {
      await updateTag.mutateAsync({
        id: t.id,
        input: {
          name: t.name,
          color: t.color,
          kind: t.kind ?? undefined,
          default_energy: t.default_energy,
          default_money: t.default_money,
          ...patch,
        },
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update tag");
    }
  };

  const toggleKind = (t: Tag) =>
    saveTag(t, { kind: t.kind === "people" ? "general" : "people" });

  const changeColor = (t: Tag, color: string) => saveTag(t, { color });

  // Empty input clears a default; a number sets it.
  const changeDefault = (t: Tag, resource: "default_energy" | "default_money", value: string) =>
    saveTag(t, { [resource]: value.trim() === "" ? null : value });

  const startRename = (t: Tag) => {
    setEditingId(t.id);
    setEditName(t.name);
  };

  const saveRename = async (t: Tag) => {
    const next = editName.trim();
    if (!next || next === t.name) {
      setEditingId(null);
      return;
    }
    await saveTag(t, { name: next });
    setEditingId(null);
  };

  // Budgets scoped to this tag are deleted with it (FK cascade) — cheap client signal.
  const budgetsUsing = (id: string) => (budgets ?? []).filter((b) => b.tag_id === id).length;

  const confirmRemove = async () => {
    if (!pendingDelete) return;
    setError(null);
    try {
      await deleteTag.mutateAsync(pendingDelete.id);
      setPendingDelete(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete tag");
    }
  };

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Tags</h2>
      <form onSubmit={add} className="row" style={{ alignItems: "flex-end" }}>
        <div style={{ flex: 2 }}>
          <label htmlFor="tag-name">Name</label>
          <input id="tag-name" value={name} onChange={(e) => setName(e.target.value)} required />
        </div>
        <div style={{ flex: 1 }}>
          <label htmlFor="tag-kind">Kind</label>
          <select id="tag-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="general">general</option>
            <option value="people">people</option>
          </select>
        </div>
        <div style={{ flex: 1 }}>
          <label htmlFor="tag-default-energy">Default energy</label>
          <input
            id="tag-default-energy"
            type="number"
            min={-5}
            max={5}
            step="0.5"
            value={newEnergy}
            onChange={(e) => setNewEnergy(e.target.value)}
            placeholder="optional"
          />
        </div>
        <div style={{ flex: 1 }}>
          <label htmlFor="tag-default-money">Default money</label>
          <input
            id="tag-default-money"
            type="number"
            min={0}
            step="any"
            value={newMoney}
            onChange={(e) => setNewMoney(e.target.value)}
            placeholder="optional"
          />
        </div>
        <button type="submit">Add</button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {tagsError ? (
        <QueryError message="Couldn't load your tags." onRetry={refetchTags} />
      ) : (
        <ul className="tag-manage-list">
          {(tags ?? []).map((t) => (
            <li key={t.id}>
              <input
                type="color"
                aria-label={`Colour for ${t.name}`}
                value={t.color}
                onChange={(e) => changeColor(t, e.target.value)}
                style={{ width: 32, height: 32, padding: 0, border: "none", background: "none" }}
              />
              {editingId === t.id ? (
                <input
                  aria-label={`Rename ${t.name}`}
                  value={editName}
                  autoFocus
                  onChange={(e) => setEditName(e.target.value)}
                  onBlur={() => saveRename(t)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") saveRename(t);
                    if (e.key === "Escape") setEditingId(null);
                  }}
                />
              ) : (
                <span className="tag-chip selected" style={{ background: t.color }}>
                  {t.name}
                </span>
              )}
              {editingId !== t.id && (
                <button className="secondary" onClick={() => startRename(t)}>
                  Rename
                </button>
              )}
              <button className="secondary" onClick={() => toggleKind(t)}>
                {t.kind === "people" ? "people ✓" : "mark people"}
              </button>
              <label className="tag-default" title="Default energy seeded onto new events">
                <span>energy</span>
                <input
                  type="number"
                  min={-5}
                  max={5}
                  step="0.5"
                  aria-label={`Default energy for ${t.name}`}
                  defaultValue={t.default_energy ?? ""}
                  placeholder="–"
                  onBlur={(e) => changeDefault(t, "default_energy", e.target.value)}
                />
              </label>
              <label className="tag-default" title="Default money seeded onto new events">
                <span>money</span>
                <input
                  type="number"
                  min={0}
                  step="any"
                  aria-label={`Default money for ${t.name}`}
                  defaultValue={t.default_money ?? ""}
                  placeholder="–"
                  onBlur={(e) => changeDefault(t, "default_money", e.target.value)}
                />
              </label>
              <button className="danger" onClick={() => setPendingDelete(t)}>
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
      {pendingDelete && (
        <ConfirmDialog
          title={`Delete tag "${pendingDelete.name}"?`}
          message={
            <>
              <p style={{ marginTop: 0 }}>
                Deleting this tag removes it from any events it's applied to. This can't be undone.
              </p>
              {budgetsUsing(pendingDelete.id) > 0 && (
                <p className="error" role="alert" style={{ marginBottom: 0 }}>
                  {budgetsUsing(pendingDelete.id)} budget
                  {budgetsUsing(pendingDelete.id) === 1 ? "" : "s"} scoped to this tag will be
                  deleted too.
                </p>
              )}
            </>
          }
          confirmLabel="Delete tag"
          busy={deleteTag.isPending}
          onConfirm={confirmRemove}
          onCancel={() => setPendingDelete(null)}
        />
      )}
    </div>
  );
}
