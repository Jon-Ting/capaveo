"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useCreateBudget, useDeleteBudget, useUpdateBudget, useBudgets } from "../lib/budgets";
import { useTags } from "../lib/events";
import { formatEnergy, formatHours, formatMoney } from "../lib/format";
import type { Budget, ResourceKey } from "../lib/types";
import { ConfirmDialog } from "./ConfirmDialog";
import { QueryError } from "./QueryState";

const RESOURCES: ResourceKey[] = ["time", "energy", "money"];
const GRANULARITIES = ["day", "week", "month", "year"] as const;

// Capitalize a select-option label while leaving its underlying value untouched.
const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

// Format a budget limit in the resource's own units: hours, signed energy, money.
function formatLimit(resource: ResourceKey, amount: string): string {
  const n = Number(amount);
  if (resource === "time") return formatHours(n, { unit: true });
  if (resource === "money") return formatMoney(n);
  return formatEnergy(n);
}

export function BudgetManager() {
  const { data: budgets, isError: budgetsError, refetch: refetchBudgets } = useBudgets();
  const { data: tags } = useTags();
  const createBudget = useCreateBudget();
  const updateBudget = useUpdateBudget();
  const deleteBudget = useDeleteBudget();

  const [resource, setResource] = useState<ResourceKey>("energy");
  const [granularity, setGranularity] = useState<(typeof GRANULARITIES)[number]>("week");
  const [limit, setLimit] = useState("");
  const [tagId, setTagId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Budget | null>(null);
  // The budget currently being edited inline, and the limit typed into its field.
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editLimit, setEditLimit] = useState("");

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

  const startEdit = (b: Budget) => {
    setError(null);
    setEditingId(b.id);
    setEditLimit(b.limit_amount);
  };

  // Save an inline edit: only the limit changes; scope stays fixed (the scope is
  // the budget's identity, so changing it would be a different budget).
  const saveEdit = async (b: Budget) => {
    setError(null);
    try {
      await updateBudget.mutateAsync({
        id: b.id,
        input: {
          resource_key: b.resource_key,
          granularity: b.granularity,
          limit_amount: editLimit,
          tag_id: b.tag_id,
        },
      });
      setEditingId(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update budget");
    }
  };

  const confirmRemove = async () => {
    if (!pendingDelete) return;
    setError(null);
    try {
      await deleteBudget.mutateAsync(pendingDelete.id);
      setPendingDelete(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete budget");
    }
  };

  const describe = (b: Budget) => {
    const scope = b.tag_id ? ` · ${tagName(b.tag_id) ?? "tag"}` : "";
    return `${b.resource_key} ≤ ${formatLimit(b.resource_key, b.limit_amount)} / ${b.granularity}${scope}`;
  };

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Budgets</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        Set a ceiling per resource and period. The load chart flags any period over its budget; the
        calendar marks breached days (daily budgets only).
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
                {capitalize(r)}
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
                {capitalize(g)}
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
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {budgetsError ? (
        <QueryError message="Couldn't load your budgets." onRetry={refetchBudgets} />
      ) : (
        <ul className="tag-manage-list">
          {(budgets ?? []).map((b) => (
            <li key={b.id}>
              {editingId === b.id ? (
                <>
                  <span>
                    {capitalize(b.resource_key)} ≤{" "}
                    <input
                      type="number"
                      min="0"
                      step="0.1"
                      value={editLimit}
                      onChange={(e) => setEditLimit(e.target.value)}
                      aria-label={`Limit for ${describe(b)}`}
                      style={{ width: "6rem" }}
                    />{" "}
                    / {b.granularity}
                    {b.tag_id ? ` · ${tagName(b.tag_id) ?? "tag"}` : ""}
                  </span>
                  <span className="row" style={{ gap: "0.5rem" }}>
                    <button onClick={() => saveEdit(b)} disabled={updateBudget.isPending}>
                      Save
                    </button>
                    <button className="secondary" onClick={() => setEditingId(null)}>
                      Cancel
                    </button>
                  </span>
                </>
              ) : (
                <>
                  <span>{describe(b)}</span>
                  <span className="row" style={{ gap: "0.5rem" }}>
                    <button className="secondary" onClick={() => startEdit(b)}>
                      Edit
                    </button>
                    <button className="danger" onClick={() => setPendingDelete(b)}>
                      Delete
                    </button>
                  </span>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {pendingDelete && (
        <ConfirmDialog
          title="Delete budget?"
          message={
            <p style={{ margin: 0 }}>
              Delete the budget for {describe(pendingDelete)}? This can&apos;t be undone.
            </p>
          }
          confirmLabel="Delete budget"
          busy={deleteBudget.isPending}
          onConfirm={confirmRemove}
          onCancel={() => setPendingDelete(null)}
        />
      )}
    </div>
  );
}
