"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiError } from "../lib/api";
import { useChangePassword, useDeleteAccount, useSession } from "../lib/auth";
import { ConfirmDialog } from "./ConfirmDialog";

// Account basics (task 6.2): change password, and delete the account with all its
// data. Password reset by email is deferred (needs an email provider).
export function AccountPanel() {
  const { data: user } = useSession();
  const router = useRouter();
  const changePassword = useChangePassword();
  const deleteAccount = useDeleteAccount();

  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [pwError, setPwError] = useState<string | null>(null);
  const [pwDone, setPwDone] = useState(false);

  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);

  if (!user) return null;

  const submitPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwError(null);
    setPwDone(false);
    if (next !== confirm) {
      setPwError("The new passwords don't match");
      return;
    }
    try {
      await changePassword.mutateAsync({ current_password: current, new_password: next });
      setCurrent("");
      setNext("");
      setConfirm("");
      setPwDone(true);
    } catch (err) {
      setPwError(err instanceof ApiError ? err.message : "Could not change the password");
    }
  };

  const confirmDelete = async () => {
    setDeleteError(null);
    try {
      await deleteAccount.mutateAsync(deletePassword);
      // Account and cache are gone; send the user to a signed-out page.
      router.replace("/register");
    } catch (err) {
      setDeleteError(err instanceof ApiError ? err.message : "Could not delete the account");
    }
  };

  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Account</h2>

      <h3>Change password</h3>
      <form onSubmit={submitPassword} style={{ display: "grid", gap: "0.5rem", maxWidth: "20rem" }}>
        <label className="inline-label">
          Current password
          <input
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => {
              setCurrent(e.target.value);
              setPwError(null);
            }}
            required
          />
        </label>
        <label className="inline-label">
          New password
          <input
            type="password"
            autoComplete="new-password"
            minLength={8}
            value={next}
            onChange={(e) => {
              setNext(e.target.value);
              setPwError(null);
            }}
            required
          />
        </label>
        <label className="inline-label">
          Confirm new password
          <input
            type="password"
            autoComplete="new-password"
            minLength={8}
            value={confirm}
            onChange={(e) => {
              setConfirm(e.target.value);
              setPwError(null);
            }}
            required
          />
        </label>
        <button type="submit" disabled={changePassword.isPending} aria-busy={changePassword.isPending}>
          {changePassword.isPending ? "Saving…" : "Change password"}
        </button>
      </form>
      {pwError && (
        <p role="alert" className="error">
          {pwError}
        </p>
      )}
      {pwDone && (
        <p role="status" style={{ color: "var(--muted)" }}>
          Password changed.
        </p>
      )}

      <h3 style={{ marginTop: "1.5rem" }}>Delete account</h3>
      <p style={{ color: "var(--muted)", marginTop: "0.25rem" }}>
        Permanently delete your account and all of its data — events, tags, budgets and calendar
        connections. This can&apos;t be undone.
      </p>
      <button
        type="button"
        className="danger"
        onClick={() => {
          setConfirmingDelete(true);
          setDeletePassword("");
          setDeleteError(null);
        }}
      >
        Delete my account
      </button>

      {confirmingDelete && (
        <ConfirmDialog
          title="Delete your account?"
          message={
            <div style={{ margin: 0 }}>
              <p style={{ marginTop: 0 }}>
                This permanently removes your account and all your data. Enter your password to
                confirm.
              </p>
              <label className="inline-label">
                Password
                <input
                  type="password"
                  autoComplete="current-password"
                  value={deletePassword}
                  onChange={(e) => {
                    setDeletePassword(e.target.value);
                    setDeleteError(null);
                  }}
                />
              </label>
              {deleteError && (
                <p role="alert" className="error" style={{ marginBottom: 0 }}>
                  {deleteError}
                </p>
              )}
            </div>
          }
          confirmLabel="Delete forever"
          busy={deleteAccount.isPending}
          onConfirm={confirmDelete}
          onCancel={() => setConfirmingDelete(false)}
        />
      )}
    </div>
  );
}
