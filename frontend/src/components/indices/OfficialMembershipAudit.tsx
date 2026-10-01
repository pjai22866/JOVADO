"use client";

import { useEffect, useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import { ApiError, getIndexMembershipAudit, syncIndexOfficialMembership } from "@/lib/api";
import type { IndexMembershipAudit } from "@/types/all-index";

function AuditList({ title, symbols, tone }: { title: string; symbols: string[]; tone: "up" | "down" }) {
  const [open, setOpen] = useState(false);
  if (symbols.length === 0) return null;
  return (
    <div className="rounded-xl border p-3" style={{ borderColor: "var(--border-default)", backgroundColor: "var(--surface)" }}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{title}</span>
        <Badge tone={tone}>{symbols.length}</Badge>
      </div>
      <button type="button" onClick={() => setOpen((value) => !value)} className="mt-2 text-xs underline focus-visible:outline focus-visible:outline-2" style={{ color: "var(--accent-up-text)", outlineColor: "var(--accent-up)" }}>
        {open ? "Hide symbols" : "View symbols"}
      </button>
      {open && <p className="mt-2 break-words text-xs leading-5" style={{ color: "var(--text-secondary)" }}>{symbols.join(" · ")}</p>}
    </div>
  );
}

export function OfficialMembershipAudit({ indexName, onSynced }: { indexName: string; onSynced: () => void }) {
  const [data, setData] = useState<IndexMembershipAudit | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getIndexMembershipAudit(indexName)
      .then((result) => { if (active) { setData(result); setError(null); } })
      .catch((cause) => { if (active) setError(cause instanceof ApiError ? cause.message : "Couldn't verify the official constituent list."); });
    return () => { active = false; };
  }, [indexName]);

  async function sync() {
    setSyncing(true);
    setMessage(null);
    try {
      const result = await syncIndexOfficialMembership(indexName);
      setMessage(`Official list synchronized: ${result.official_count} constituents.`);
      const refreshed = await getIndexMembershipAudit(indexName);
      setData(refreshed);
      onSynced();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Official constituent synchronization failed; no list was changed.");
    } finally {
      setSyncing(false);
    }
  }

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Official universe audit</p>
          <h3 className="mt-1 font-[family-name:var(--font-heading)] text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Are all {indexName} constituents loaded?</h3>
          <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--text-secondary)" }}>
            This checks JOVADO&apos;s local list against the official Nifty Indices constituent CSV. Nothing changes unless you press Sync.
          </p>
        </div>
        {data && <Badge tone={data.source_status === "available" ? "up" : "warning"}>{data.source_status === "available" ? "Official source verified" : "Source unavailable"}</Badge>}
      </div>

      {error ? <p className="mt-4 text-sm" style={{ color: "var(--down-text)" }}>{error}</p> : !data ? <div className="mt-4 h-28 animate-pulse rounded-xl" style={{ backgroundColor: "var(--surface)" }} aria-busy="true" /> : data.source_status === "unavailable" ? <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>The official CSV is temporarily unavailable. JOVADO kept the local list unchanged.</p> : (
        <>
          <div className="mt-4 grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl p-3" style={{ backgroundColor: "var(--accent-dim)" }}><p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>Official constituents</p><p className="mt-1 text-xl font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>{data.official_count}</p></div>
            <div className="rounded-xl p-3" style={{ backgroundColor: "var(--accent-dim)" }}><p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>Loaded locally</p><p className="mt-1 text-xl font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>{data.local_count}</p></div>
            <div className="rounded-xl p-3" style={{ backgroundColor: "var(--accent-dim)" }}><p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>Verified overlap</p><p className="mt-1 text-xl font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>{data.coverage_count}/{data.official_count}</p></div>
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <AuditList title="Official symbols missing locally" symbols={data.missing_from_local} tone="down" />
            <AuditList title="Local symbols not in current official list" symbols={data.local_not_in_official} tone="down" />
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button type="button" disabled={syncing} onClick={sync} className="rounded-lg px-4 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--accent-contrast)" }}>{syncing ? "Synchronizing…" : "Sync official constituents"}</button>
            <a href={data.source_url} target="_blank" rel="noreferrer" className="text-xs underline" style={{ color: "var(--accent-up-text)" }}>Open official Nifty CSV ↗</a>
          </div>
          {message && <p className="mt-3 text-sm" style={{ color: "var(--accent-up-text)" }}>{message}</p>}
        </>
      )}
    </GlassCard>
  );
}
