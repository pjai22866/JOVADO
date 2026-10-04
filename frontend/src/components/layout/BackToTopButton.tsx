"use client";

import { useEffect, useState } from "react";

/**
 * One shared page-level control for every JOVADO screen. It only changes the
 * scroll position of the current page: it never changes a tab, route or the
 * filters the user has already selected.
 */
export function BackToTopButton() {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const updateVisibility = () => setVisible(window.scrollY > 280);
    updateVisibility();
    window.addEventListener("scroll", updateVisibility, { passive: true });
    return () => window.removeEventListener("scroll", updateVisibility);
  }, []);

  function returnToCurrentPageStart() {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  }

  return (
    <button
      type="button"
      onClick={returnToCurrentPageStart}
      className={`fixed bottom-24 right-5 z-40 inline-flex min-h-11 items-center gap-2 rounded-full border px-4 py-2 text-sm font-bold shadow-lg transition-all sm:bottom-6 ${
        visible ? "translate-y-0 opacity-100" : "pointer-events-none translate-y-3 opacity-0"
      }`}
      style={{
        borderColor: "var(--accent-up)",
        backgroundColor: "var(--surface-raised)",
        color: "var(--accent-up-text)",
      }}
      aria-label="Return to the top of this page"
      title="Back to top"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4 fill-none stroke-current" strokeWidth="2.25">
        <path d="m6 14 6-6 6 6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span>Top</span>
    </button>
  );
}
