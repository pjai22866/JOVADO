"use client";

import { useCallback, useEffect, useState } from "react";
import { getChartIntelligenceConfig, getUpstoxStatus, upstoxLoginUrl, type UpstoxStatus } from "@/lib/api";
import { usePageVisibility } from "@/hooks/usePageVisibility";

// The status is useful in the global navigation, but it does not need to keep
// polling while a user is reading the dashboard.  We check on first render and
// when the browser returns to the foreground, which still catches an overnight
// token expiry without leaving a permanent background timer on every page.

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
  const refreshStatus = useCallback(() => {
    return Promise.allSettled([getUpstoxStatus(), getChartIntelligenceConfig()]).then(([oauth, chart]) => {
      if (oauth.status === "fulfilled" && oauth.value.connected) {
        return oauth.value;
      }
      if (chart.status === "fulfilled" && chart.value.live_analysis_enabled) {
        return { connected: false, configured_unverified: true, user_name: "Token saved" };
      }
      return { connected: false };
    });
  }, []);

  useEffect(() => {
    if (!isPageVisible) return;
    let cancelled = false;

    refreshStatus()
      .then((nextStatus) => { if (!cancelled) setStatus(nextStatus); })
      .catch(() => { if (!cancelled) setStatus({ connected: false }); });
    return () => {
      cancelled = true;
    };
  }, [isPageVisible, refreshStatus]);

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
