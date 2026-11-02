import { render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { useBodyScrollLock } from "../lib/scrollLock";

function Modal() {
  useBodyScrollLock();
  return null;
}

describe("useBodyScrollLock", () => {
  afterEach(() => {
    document.body.style.overflow = "";
  });

  it("freezes body scroll while a modal is mounted and restores it on close", () => {
    document.body.style.overflow = "auto";
    const { unmount } = render(<Modal />);
    expect(document.body.style.overflow).toBe("hidden");
    unmount();
    expect(document.body.style.overflow).toBe("auto");
  });

  it("stays locked while a nested modal is still open (refcounted)", () => {
    const outer = render(<Modal />);
    const inner = render(<Modal />); // e.g. a ConfirmDialog over the EventModal
    expect(document.body.style.overflow).toBe("hidden");
    inner.unmount();
    // Outer dialog is still up, so the page must stay frozen.
    expect(document.body.style.overflow).toBe("hidden");
    outer.unmount();
    expect(document.body.style.overflow).toBe("");
  });
});
