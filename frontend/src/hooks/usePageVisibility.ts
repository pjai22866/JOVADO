"use client";

import { useEffect, useState } from "react";

/**
 * Stops background-only work such as live quotes when the browser tab is not
 * visible. The latest data is fetched again as soon as the user returns.
 */
export function usePageVisibility() {
  const [isPageVisible, setIsPageVisible] = useState(true);

  useEffect(() => {
    const update = () => {
      const next = document.visibilityState === "visible";
      setIsPageVisible((current) => current === next ? current : next);
    };

    update();
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  return isPageVisible;
}
