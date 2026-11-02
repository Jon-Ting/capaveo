"use client";

import { useEffect, useId, useRef } from "react";

import { useBodyScrollLock } from "../lib/scrollLock";

interface Props {
  title: string;
  message: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Small accessible confirmation gate for destructive actions. */
export function ConfirmDialog({
  title,
  message,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  busy = false,
  onConfirm,
  onCancel,
}: Props) {
  const headingId = useId();
  const bodyId = useId();
  const confirmRef = useRef<HTMLButtonElement>(null);
  // Keep the page behind frozen (refcounted, so stacking over the EventModal is fine).
  useBodyScrollLock();

  // Autofocus the confirm button so keyboard/AT users land inside the dialog.
  useEffect(() => {
    confirmRef.current?.focus();
  }, []);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      if (!busy) onCancel();
    }
  };

  return (
    <div
      className="modal-backdrop"
      data-testid="confirm-backdrop"
      onClick={() => {
        if (!busy) onCancel();
      }}
    >
      <div
        className="modal card"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={headingId}
        aria-describedby={bodyId}
        onKeyDown={onKeyDown}
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id={headingId} style={{ marginTop: 0 }}>
          {title}
        </h3>
        <div id={bodyId}>{message}</div>
        <div className="modal-actions">
          <div style={{ flex: 1 }} />
          <button type="button" className="secondary" onClick={onCancel} disabled={busy}>
            {cancelLabel}
          </button>
          <button
            type="button"
            className="danger"
            ref={confirmRef}
            onClick={onConfirm}
            disabled={busy}
            aria-busy={busy}
          >
            {busy ? "…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
