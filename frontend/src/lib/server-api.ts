import "server-only";

import { apiFetch } from "./api";
import type { SymbolResearchResponse } from "@/types/research-v2";

/** Server-rendered research uses the private bridge, never a browser header. */
export function getServerSymbolResearchReport(symbol: string): Promise<SymbolResearchResponse> {
  const token = process.env.TRADON_API_BRIDGE_TOKEN;
  return apiFetch("/api/v1/research-v2/symbol-report", {
    method: "POST",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { "x-tradon-api-bridge": token } : {}),
    },
    body: JSON.stringify({
      symbol: symbol.trim().toUpperCase(),
      include_charts: true,
      include_comparison: false,
    }),
  });
}
