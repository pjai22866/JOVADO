"use client";

import { useEffect, useState } from "react";
import { getChartIntelligenceConfig, getUpstoxStatus, upstoxLoginUrl, type UpstoxStatus } from "@/lib/api";
import { usePageVisibility } from "@/hooks/usePageVisibility";

// Upstox tokens always expire at 3:30 AM IST the next day (no refresh
// flow), so a session left open overnight needs to notice the flip from
// connected -> disconnected on its own -- poll + refetch on tab focus.
const POLL_MS = 60_000;

function formatExpiry(iso?: string | null) {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  });
}

export function UpstoxStatusBadge() {
  const [status, setStatus] = useState<(UpstoxStatus & { configured_unverified?: boolean }) | null>(null);
  const isPageVisible = usePageVisibility();

  useEffect(() => {
    if (!isPageVisible) return;
    let cancelled = false;
    function poll() {
      Promise.allSettled([getUpstoxStatus(), getChartIntelligenceConfig()]).then(([oauth, chart]) => {
        if (cancelled) return;
        if (oauth.status === "fulfilled" && oauth.value.connected) {
          setStatus(oauth.value);
          return;
        }
        if (chart.status === "fulfilled" && chart.value.live_analysis_enabled) {
          setStatus({ connected: false, configured_unverified: true, user_name: "Token saved" });
          return;
        }
        setStatus({ connected: false });
      });
    }
    poll();
    const id = setInterval(poll, POLL_MS);
    window.addEventListener("focus", poll);
    return () => {
      cancelled = true;
      clearInterval(id);
      window.removeEventListener("focus", poll);
    };
  }, [isPageVisible]);

  const connected = status?.connected ?? false;
  const configuredUnverified = status?.configured_unverified ?? false;

  const title =
    status === null
      ? "Checking Upstox connection..."
      : connected
        ? `Connected as ${status.user_name ?? status.email ?? "Upstox"}${status.expires_at ? ` · expires ${formatExpiry(status.expires_at)} IST` : ""}`
        : configuredUnverified
          ? "Token saved but live quote is unverified — click to renew Upstox connection"
          : "Not connected — click to connect Upstox";

  function handleClick() {
    if (connected) return;
    window.open(upstoxLoginUrl(), "_blank", "noopener,noreferrer");
  }

  return (
    <button
      onClick={handleClick}
      title={title}
      aria-label={title}
      className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium transition-colors ${
        connected ? "cursor-default" : "cursor-pointer hover:opacity-80"
      }`}
      style={{ color: "var(--text-secondary)" }}
    >
      <span
        className="h-2 w-2 rounded-full"
        style={{ backgroundColor: connected ? "var(--accent-up-text)" : configuredUnverified ? "var(--color-warning)" : "var(--down-text)" }}
      />
      Upstox
    </button>
  );
}
