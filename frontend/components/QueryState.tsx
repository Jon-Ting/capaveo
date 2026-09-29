"use client";

import { Component, type ReactNode } from "react";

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
  fallback?: ReactNode;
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

  reset = () => this.setState({ hasError: false });

  render() {
    if (this.state.hasError) {
      return (
        this.props.fallback ?? (
          <div className="card query-error" role="alert" style={{ margin: "1rem" }}>
            <p className="error" style={{ marginTop: 0 }}>
              Something went wrong rendering this page.
            </p>
            <button type="button" className="secondary" onClick={this.reset}>
              Try again
            </button>
          </div>
        )
      );
    }
    return this.props.children;
  }
}
