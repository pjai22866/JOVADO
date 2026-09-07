"use client";

import { useSyncExternalStore } from "react";
import { Badge } from "@/components/ui/Badge";

// NSE cash market hours: Mon-Fri 09:15-15:30 IST. Pure clock check, no
// holiday calendar — good enough for a hero-row status pill, not a
// trading-calendar feature. Computed client-side only (server and client
// clocks/timezones can differ) via useSyncExternalStore, the same
// pattern ThemeToggle uses, rather than setState-in-effect.
function computeIsOpen(): boolean {
  const ist = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
  const day = ist.getDay();
  if (day === 0 || day === 6) return false;
  const minutes = ist.getHours() * 60 + ist.getMinutes();
  return minutes >= 9 * 60 + 15 && minutes <= 15 * 60 + 30;
}

function subscribe(callback: () => void) {
  const id = setInterval(callback, 60_000);
  return () => clearInterval(id);
}

function getServerSnapshot(): boolean | null {
  return null;
}

export function MarketStatus() {
  const isOpen = useSyncExternalStore(subscribe, computeIsOpen, getServerSnapshot);

  if (isOpen === null) return null;
  return <Badge tone={isOpen ? "up" : "dim"}>{isOpen ? "Market open" : "Market closed"}</Badge>;
}
