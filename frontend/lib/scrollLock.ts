"use client";

import { useEffect } from "react";

// Refcount so nested dialogs (a ConfirmDialog over the EventModal) don't restore
// the page's scroll while an outer dialog is still open.
let locks = 0;
let previousOverflow = "";

/** Freeze the page behind an open modal so it can't scroll while the dialog is up. */
export function useBodyScrollLock(active = true): void {
  useEffect(() => {
    if (!active) return;
    if (locks === 0) {
      previousOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
    }
    locks += 1;
    return () => {
      locks -= 1;
      if (locks === 0) document.body.style.overflow = previousOverflow;
    };
  }, [active]);
}
