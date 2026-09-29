"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useBudgets } from "../lib/budgets";
import { useCreateTag, useDeleteTag, useTags, useUpdateTag } from "../lib/events";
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
  const [error, setError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Tag | null>(null);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await createTag.mutateAsync({ name: name.trim(), kind });
      setName("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add tag");
    }
  };

  const toggleKind = async (t: Tag) => {
    setError(null);
    try {
      await updateTag.mutateAsync({
        id: t.id,
        input: { name: t.name, color: t.color, kind: t.kind === "people" ? "general" : "people" },
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update tag");
    }
  };

  // Budgets scoped to this tag would be orphaned by a delete — cheap client signal.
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
              <span className="tag-chip selected" style={{ background: t.color }}>
                {t.name}
              </span>
              <button className="secondary" onClick={() => toggleKind(t)}>
                {t.kind === "people" ? "people ✓" : "mark people"}
              </button>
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
                  orphaned.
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
