"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useCreateBudget, useDeleteBudget, useBudgets } from "../lib/budgets";
import { useTags } from "../lib/events";
import type { Budget, ResourceKey } from "../lib/types";

const RESOURCES: ResourceKey[] = ["time", "energy", "money"];
const GRANULARITIES = ["day", "week", "month", "year"] as const;

export function BudgetManager() {
  const { data: budgets } = useBudgets();
  const { data: tags } = useTags();
  const createBudget = useCreateBudget();
  const deleteBudget = useDeleteBudget();

  const [resource, setResource] = useState<ResourceKey>("energy");
  const [granularity, setGranularity] = useState<(typeof GRANULARITIES)[number]>("week");
  const [limit, setLimit] = useState("");
  const [tagId, setTagId] = useState("");
  const [error, setError] = useState<string | null>(null);

  const tagName = (id: string | null) => tags?.find((t) => t.id === id)?.name ?? null;

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await createBudget.mutateAsync({
        resource_key: resource,
        granularity,
        limit_amount: limit,
        tag_id: tagId || null,
      });
      setLimit("");
      setTagId("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add budget");
    }
  };

  const remove = async (id: string) => {
    setError(null);
    try {
      await deleteBudget.mutateAsync(id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete budget");
    }
  };

  const describe = (b: Budget) => {
    const scope = b.tag_id ? ` · ${tagName(b.tag_id) ?? "tag"}` : "";
    return `${b.resource_key} ≤ ${b.limit_amount} / ${b.granularity}${scope}`;
  };

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Budgets</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        Set a ceiling per resource and period; the calendar and load chart flag periods that exceed it.
      </p>
      <form onSubmit={add} className="row" style={{ alignItems: "flex-end" }}>
        <div style={{ flex: 1 }}>
          <label htmlFor="b-resource">Resource</label>
          <select
            id="b-resource"
            value={resource}
            onChange={(e) => setResource(e.target.value as ResourceKey)}
          >
            {RESOURCES.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </div>
        <div style={{ flex: 1 }}>
          <label htmlFor="b-gran">Per</label>
          <select
            id="b-gran"
            value={granularity}
            onChange={(e) => setGranularity(e.target.value as (typeof GRANULARITIES)[number])}
          >
            {GRANULARITIES.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
        </div>
        <div style={{ flex: 1 }}>
          <label htmlFor="b-limit">Limit</label>
          <input
            id="b-limit"
            type="number"
            min="0"
            step="0.1"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
            required
          />
        </div>
        <div style={{ flex: 1 }}>
          <label htmlFor="b-tag">Tag (optional)</label>
          <select id="b-tag" value={tagId} onChange={(e) => setTagId(e.target.value)}>
            <option value="">— all —</option>
            {(tags ?? []).map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </div>
        <button type="submit">Add</button>
      </form>
      {error && <p className="error">{error}</p>}
      <ul className="tag-manage-list">
        {(budgets ?? []).map((b) => (
          <li key={b.id}>
            <span>{describe(b)}</span>
            <button className="danger" onClick={() => remove(b.id)}>
              Delete
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
