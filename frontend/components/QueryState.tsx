"use client";

import { Component, useState, type ReactNode } from "react";

/** A retryable error state for a failed read query. Distinct from empty states. */
export function QueryError({
  message = "Couldn't load this data.",
  onRetry,
}: {
  message?: string;
  onRetry?: () => void;
}) {
  return (
    <div className="query-error" role="alert">
      <p className="error" style={{ marginTop: 0 }}>
        {message}
      </p>
      {onRetry && (
        <button type="button" className="secondary" onClick={() => onRetry()}>
          Try again
        </button>
      )}
    </div>
  );
}

interface ErrorBoundaryProps {
  children: ReactNode;
  /** Render prop for the error state; receives a reset handler. Overrides the default card. */
  fallback?: (reset: () => void) => ReactNode;
  /** Called after an internal reset, so a parent can remount the children (e.g. retry a chunk). */
  onReset?: () => void;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

/** Catch-all for render errors so a thrown component doesn't blank the app. */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  reset = () => {
    this.setState({ hasError: false });
    this.props.onReset?.();
  };

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) return this.props.fallback(this.reset);
      return (
        <div className="card query-error" role="alert" style={{ margin: "1rem" }}>
          <p className="error" style={{ marginTop: 0 }}>
            Something went wrong rendering this page.
          </p>
          <button type="button" className="secondary" onClick={this.reset}>
            Try again
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

/**
 * Per-panel error boundary: isolates one dashboard panel so a failed render or a
 * failed dynamic-chunk load can't blank the whole dashboard. Retrying remounts the
 * child via a key bump, so a transient chunk-load failure gets a fresh import.
 */
export function PanelBoundary({ children, label }: { children: ReactNode; label?: string }) {
  const [attempt, setAttempt] = useState(0);
  return (
    <ErrorBoundary
      onReset={() => setAttempt((n) => n + 1)}
      fallback={(reset) => (
        <div className="card query-error" role="alert" style={{ marginTop: "1rem" }}>
          <p className="error" style={{ marginTop: 0 }}>
            {label ? `Couldn't load ${label}.` : "Couldn't load this panel."}
          </p>
          <button type="button" className="secondary" onClick={reset}>
            Try again
          </button>
        </div>
      )}
    >
      <div key={attempt}>{children}</div>
    </ErrorBoundary>
  );
}
