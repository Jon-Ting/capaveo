"use client";

import { useRef, useState } from "react";

import { ApiError } from "../lib/api";
import { useImportEvents, type ImportSummary } from "../lib/events";

export function EventImport() {
  const importEvents = useImportEvents();
  const inputRef = useRef<HTMLInputElement>(null);
  const [summary, setSummary] = useState<ImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setSummary(null);
    try {
      setSummary(await importEvents.mutateAsync(file));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Import failed");
    } finally {
      if (inputRef.current) inputRef.current.value = ""; // allow re-importing the same file
    }
  };

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <h2 style={{ marginTop: 0 }}>Import events (CSV)</h2>
      <p style={{ color: "var(--muted)", marginTop: "-0.5rem" }}>
        Upload a CSV in the same format as the export. Rows that fail validation are skipped.
      </p>
      <input
        ref={inputRef}
        type="file"
        accept=".csv,text/csv"
        aria-label="CSV file"
        onChange={onFile}
        disabled={importEvents.isPending}
      />
      {importEvents.isPending && <p role="status">Importing…</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {summary && (
        <div role="status" aria-live="polite">
          <p>
            Imported {summary.imported}, skipped {summary.skipped}.
          </p>
          {summary.errors.length > 0 && (
            <ul>
              {summary.errors.map((e) => (
                <li key={e.row} style={{ color: "var(--muted)" }}>
                  Row {e.row}: {e.reason}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
