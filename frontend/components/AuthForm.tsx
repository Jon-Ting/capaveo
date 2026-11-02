"use client";

import { useState } from "react";

import { ApiError } from "../lib/api";

// Mirrors the backend policy: RegisterRequest.password Field(min_length=8, max_length=72).
const PASSWORD_MIN_LENGTH = 8;

interface Props {
  title: string;
  submitLabel: string;
  onSubmit: (email: string, password: string) => Promise<void>;
  footer: React.ReactNode;
  mode?: "login" | "register";
  notice?: string;
}

export function AuthForm({ title, submitLabel, onSubmit, footer, mode = "login", notice }: Props) {
  const isRegister = mode === "register";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (isRegister && password !== confirm) {
      setError("Passwords do not match");
      return;
    }
    setBusy(true);
    try {
      await onSubmit(email, password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <div className="card">
        <h1 style={{ marginTop: 0 }}>{title}</h1>
        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}
        {/* Any edit to a field clears a stale error (change events bubble to the form). */}
        <form onSubmit={submit} onChange={() => setError(null)}>
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            autoFocus
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete={isRegister ? "new-password" : "current-password"}
            minLength={isRegister ? PASSWORD_MIN_LENGTH : undefined}
            aria-describedby={isRegister ? "password-hint" : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          {isRegister && (
            <p id="password-hint" className="field-hint" style={{ fontSize: "0.8rem" }}>
              Use at least {PASSWORD_MIN_LENGTH} characters.
            </p>
          )}
          {isRegister && (
            <>
              <label htmlFor="confirm-password">Confirm password</label>
              <input
                id="confirm-password"
                type="password"
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                required
              />
            </>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={busy}
            aria-busy={busy}
            style={{ marginTop: "1rem", width: "100%" }}
          >
            {busy ? `${submitLabel}…` : submitLabel}
          </button>
        </form>
        <p style={{ marginBottom: 0, fontSize: "0.85rem" }}>{footer}</p>
      </div>
    </div>
  );
}
