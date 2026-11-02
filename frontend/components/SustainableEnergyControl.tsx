"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useSession, useUpdateSustainableEnergy } from "../lib/auth";
import { formatEnergy } from "../lib/format";

// A weekly energy target the forecast uses instead of the recent average when no energy
// budget is set. Blank means "no target" and leaves the forecast on the recent baseline.
export function SustainableEnergyControl() {
  const { data: user } = useSession();
  const update = useUpdateSustainableEnergy();
  const [value, setValue] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!user) return null;

  const stored = user.sustainable_weekly_energy;
  // `value` is the draft once the user types; until then show the stored level.
  const current = value ?? (stored ?? "");

  const save = async (next: string) => {
    setError(null);
    try {
      await update.mutateAsync(next.trim() === "" ? null : next);
      setValue(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the sustainable level");
    }
  };

  const clear = async () => {
    setValue("");
    await save("");
  };

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Sustainable weekly energy</h2>
      <p style={{ color: "var(--muted)", margin: "0.25rem 0 0.75rem" }}>
        The weekly energy you can take on without burning out. When set and you have no energy
        budget, the forecast compares each stretch against this level instead of your recent
        average. Leave it blank to use your recent average.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save(current);
        }}
        style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}
      >
        <label className="inline-label">
          Level per week
          <input
            type="number"
            min={0}
            step="0.1"
            value={current}
            placeholder="none"
            onChange={(e) => setValue(e.target.value)}
            disabled={update.isPending}
            aria-busy={update.isPending}
          />
        </label>
        <button type="submit" disabled={update.isPending}>
          Save
        </button>
        {stored !== null && (
          <button type="button" className="secondary" onClick={() => void clear()} disabled={update.isPending}>
            Clear
          </button>
        )}
      </form>
      {stored !== null && value === null && (
        <p className="hint" style={{ marginBottom: 0 }}>
          Current target: {formatEnergy(Number(stored))} per week.
        </p>
      )}
      {error && (
        <span role="alert" className="error">
          {error}
        </span>
      )}
    </div>
  );
}
