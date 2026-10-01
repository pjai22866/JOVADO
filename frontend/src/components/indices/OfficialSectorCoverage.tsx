"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getAllSectorMembershipAudits } from "@/lib/api";
import type { IndexMembershipAudit, SectorMembershipAuditResponse } from "@/types/all-index";

function auditState(audit: IndexMembershipAudit): { label: string; tone: "up" | "warning" | "down" } {
  if (audit.source_status !== "available") return { label: "Source unavailable", tone: "warning" };
  if (audit.missing_from_local.length === 0 && audit.local_not_in_official.length === 0) return { label: "Matched", tone: "up" };
  return { label: "Needs review", tone: "down" };
}

export function OfficialSectorCoverage({ onOpenSector }: { onOpenSector: (indexName: string) => void }) {
  const [data, setData] = useState<SectorMembershipAuditResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function verify() {
    setLoading(true);
    setError(null);
    try {
      setData(await getAllSectorMembershipAudits());
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Couldn't verify official sector memberships.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Official universe control</p>
          <h2 className="mt-1 font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Verify every sector&apos;s stock universe</h2>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>Cross-check all locally loaded sector constituents against official Nifty Indices CSVs. This is read-only; syncing remains an explicit action inside each sector.</p>
        </div>
        <button type="button" disabled={loading} onClick={verify} className="rounded-lg px-4 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--accent-contrast)" }}>{loading ? "Verifying…" : "Verify all sectors"}</button>
      </div>

      {error && <p className="mt-4 text-sm" style={{ color: "var(--down-text)" }}>{error}</p>}
      {data && (
        <>
          <div className="mt-4 flex flex-wrap gap-2">
            <Badge tone="dim">{data.total_sectors} sectors checked</Badge>
            <Badge tone="up">{data.fully_matched} fully matched</Badge>
            <Badge tone="warning">{data.official_sources_available}/{data.total_sectors} official sources available</Badge>
          </div>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[700px] text-left text-xs">
              <thead style={{ color: "var(--text-secondary)" }}><tr className="border-b" style={{ borderColor: "var(--border-default)" }}><th className="px-2 py-2 font-medium">Sector index</th><th className="px-2 py-2 text-right font-medium">Official</th><th className="px-2 py-2 text-right font-medium">Local</th><th className="px-2 py-2 text-right font-medium">Missing</th><th className="px-2 py-2 text-right font-medium">Extra</th><th className="px-2 py-2 font-medium">Status</th></tr></thead>
              <tbody>{data.audits.map((audit) => {
                const state = auditState(audit);
                return <tr key={audit.index_name} className="border-b" style={{ borderColor: "var(--border-default)" }}><td className="px-2 py-3"><button type="button" onClick={() => onOpenSector(audit.index_name)} className="font-semibold hover:underline focus-visible:outline focus-visible:outline-2" style={{ color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>{audit.index_name}</button></td><td className="px-2 py-3 text-right tabular-nums" style={{ color: "var(--text-primary)" }}>{audit.official_count ?? "—"}</td><td className="px-2 py-3 text-right tabular-nums" style={{ color: "var(--text-primary)" }}>{audit.local_count}</td><td className="px-2 py-3 text-right tabular-nums" style={{ color: audit.missing_from_local.length ? "var(--down-text)" : "var(--text-secondary)" }}>{audit.missing_from_local.length}</td><td className="px-2 py-3 text-right tabular-nums" style={{ color: audit.local_not_in_official.length ? "var(--down-text)" : "var(--text-secondary)" }}>{audit.local_not_in_official.length}</td><td className="px-2 py-3"><Badge tone={state.tone}>{state.label}</Badge></td></tr>;
              })}</tbody>
            </table>
          </div>
          <p className="mt-3 text-xs" style={{ color: "var(--text-secondary)" }}>Click a sector index to open its detailed audit. No local membership list changes until you use that sector&apos;s Sync button.</p>
        </>
      )}
    </GlassCard>
  );
}
