"use client";

import { useEffect } from "react";
import { createPortal } from "react-dom";
import type { ReactNode } from "react";

// First modal/dialog/portal component in the app (verified via a repo-wide
// search before building this) — kept generic and content-agnostic so it's
// reusable beyond the quick-look chart it was built for, rather than
// index-chart-specific.
export function Modal({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  return createPortal(
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center p-4"
      style={{ backgroundColor: "color-mix(in srgb, black 55%, transparent)" }}
      onClick={onClose}
    >
      <div
        className="max-h-[90vh] overflow-y-auto rounded-2xl border p-5 backdrop-blur-xl backdrop-saturate-150"
        style={{
          borderColor: "color-mix(in srgb, var(--accent-up) 22%, var(--border))",
          backgroundColor: "var(--surface)",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </div>
    </div>,
    document.body
  );
}
