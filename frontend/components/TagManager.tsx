"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useCreateTag, useDeleteTag, useTags, useUpdateTag } from "../lib/events";
import type { Tag } from "../lib/types";

export function TagManager() {
  const { data: tags } = useTags();
  const createTag = useCreateTag();
  const updateTag = useUpdateTag();
  const deleteTag = useDeleteTag();

  const [name, setName] = useState("");
  const [kind, setKind] = useState("general");
  const [error, setError] = useState<string | null>(null);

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

  const remove = async (id: string) => {
    setError(null);
    try {
      await deleteTag.mutateAsync(id);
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
      {error && <p className="error">{error}</p>}
      <ul className="tag-manage-list">
        {(tags ?? []).map((t) => (
          <li key={t.id}>
            <span className="tag-chip selected" style={{ background: t.color }}>
              {t.name}
            </span>
            <button className="secondary" onClick={() => toggleKind(t)}>
              {t.kind === "people" ? "people ✓" : "mark people"}
            </button>
            <button className="danger" onClick={() => remove(t.id)}>
              Delete
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
