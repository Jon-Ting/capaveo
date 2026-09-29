"use client";

/** Shared loading indicator with consistent wording. */
export function Loading({
  label = "Loading…",
  brand = false,
}: {
  label?: string;
  /** Full-page first-load / auth-gate treatment: wraps the spinner in the branded card. */
  brand?: boolean;
}) {
  const spinner = (
    <div className="loading" role="status" aria-live="polite">
      <span className="loading-skeleton" aria-hidden="true" />
      <span className="loading-label">{label}</span>
    </div>
  );

  if (!brand) return spinner;

  return (
    <div className="auth-wrap">
      <div className="card loading-brand">
        <p className="loading-brand-mark">Capaveo</p>
        {spinner}
      </div>
    </div>
  );
}
