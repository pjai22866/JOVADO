"use client";

import { useCallback, useEffect, useRef } from "react";
import { usePathname } from "next/navigation";

const CLEAR_AFTER_MS = 12_000;

/** Gives immediate, visible feedback for every internal navigation click. */
export function NavigationProgress() {
  const pathname = usePathname();
  const timeoutRef = useRef<number | null>(null);
  const bannerRef = useRef<HTMLDivElement>(null);
  const destinationRef = useRef<HTMLSpanElement>(null);

  const hide = useCallback(() => {
    bannerRef.current?.setAttribute("hidden", "");
    if (timeoutRef.current) window.clearTimeout(timeoutRef.current);
    timeoutRef.current = null;
  }, []);

  useEffect(() => {
    hide();
  }, [hide, pathname]);

  useEffect(() => {
    const beginNavigation = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const target = event.target instanceof Element ? event.target.closest("a[href]") : null;
      if (!(target instanceof HTMLAnchorElement) || target.target || target.hasAttribute("download")) return;

      const url = new URL(target.href, window.location.href);
      const current = new URL(window.location.href);
      const isSamePage = url.pathname === current.pathname && url.search === current.search && url.hash === current.hash;
      if (url.origin !== current.origin || isSamePage) return;

      // Intentionally update the tiny status element directly instead of
      // scheduling React state during the capture phase. A state render here
      // can unmount Next's clicked Link before its own navigation handler.
      const destination = target.textContent?.trim() || "page";
      if (destinationRef.current) destinationRef.current.textContent = `Opening ${destination}…`;
      bannerRef.current?.removeAttribute("hidden");
      if (timeoutRef.current) window.clearTimeout(timeoutRef.current);
      timeoutRef.current = window.setTimeout(() => {
        bannerRef.current?.setAttribute("hidden", "");
        timeoutRef.current = null;
      }, CLEAR_AFTER_MS);
    };

    document.addEventListener("click", beginNavigation, true);
    return () => {
      document.removeEventListener("click", beginNavigation, true);
      hide();
    };
  }, [hide]);

  return (
    <div ref={bannerRef} hidden className="pointer-events-none fixed inset-x-0 top-0 z-[70]" role="status" aria-live="polite">
      <div className="h-1 w-full overflow-hidden" style={{ backgroundColor: "var(--accent-dim)" }}>
        <div className="h-full w-2/5 animate-pulse rounded-full" style={{ backgroundColor: "var(--accent-up)" }} />
      </div>
      <span ref={destinationRef} className="absolute right-4 top-3 rounded-full border px-3 py-1 text-xs font-medium shadow-lg" style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text-primary)" }}>
        Opening page…
      </span>
    </div>
  );
}
