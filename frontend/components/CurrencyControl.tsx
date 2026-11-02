"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";
import { useSession, useUpdateCurrency } from "../lib/auth";

// A short list of common ISO 4217 codes. Any stored code outside the list is added so
// the select always shows the user's current choice (the backend accepts any ^[A-Z]{3}$).
const COMMON = ["USD", "EUR", "GBP", "AUD", "CAD", "NZD", "JPY", "CHF", "INR", "SGD"];

export function CurrencyControl() {
  const { data: user } = useSession();
  const update = useUpdateCurrency();
  const [error, setError] = useState<string | null>(null);

  if (!user) return null;

  const current = user.currency;
  const options = COMMON.includes(current) ? COMMON : [current, ...COMMON];

  const save = async (currency: string) => {
    setError(null);
    try {
      await update.mutateAsync(currency);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not change the currency");
    }
  };

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Currency</h2>
      <p style={{ color: "var(--muted)", margin: "0.25rem 0 0.75rem" }}>
        The currency money amounts are shown in across the app.
      </p>
      <label className="inline-label">
        Currency
        <select
          value={current}
          onChange={(e) => save(e.target.value)}
          disabled={update.isPending}
          aria-busy={update.isPending}
        >
          {options.map((code) => (
            <option key={code} value={code}>
              {code}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <span role="alert" className="error">
          {error}
        </span>
      )}
    </div>
  );
}
