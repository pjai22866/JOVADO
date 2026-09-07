"use client";

import { Badge } from "@/components/ui/Badge";
import type { DeliveryState, ObvTrend } from "@/types/all-index";
import type { AllMatchesRow } from "@/types/scan-hub-matches";

// Reuses the exact OBV/Deliv pill pattern + ObvTrend/DeliveryState types
// from Indices' IndexConstituentFilters.tsx (same "OBV/Delivery trend"
// signals, same non-composite framing) rather than a second
// implementation. minMatched is the one genuinely new filter this view
// needs -- a raw scanner-hit count, not a weighted "conviction" score.
export interface AllMatchesFilterState {
  minMatched: number;
  obv: Set<Exclude<ObvTrend, "-">>;
  deliv: Set<Exclude<DeliveryState, "-">>;
  minSeasonWin: number;
  minSeasonRet: number;
}

export const DEFAULT_ALL_MATCHES_FILTER_STATE: AllMatchesFilterState = {
  minMatched: 1,
  obv: new Set(),
  deliv: new Set(),
  minSeasonWin: 0,
  minSeasonRet: -10,
};

const OBV_OPTIONS: Exclude<ObvTrend, "-">[] = ["Rising", "Falling"];
const DELIV_OPTIONS: Exclude<DeliveryState, "-">[] = ["high", "mid", "low"];

function Pill({ active, label, onClick }: { active: boolean; label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="rounded-full px-3 py-1 text-xs"
      style={{
        backgroundColor: active ? "var(--accent-dim)" : "transparent",
        color: active ? "var(--accent-up-text)" : "var(--text-secondary)",
        border: `1px solid ${active ? "var(--accent-up)" : "var(--border)"}`,
      }}
    >
      {label}
    </button>
  );
}

function toggle<T>(set: Set<T>, value: T): Set<T> {
  const next = new Set(set);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  return next;
}

export function AllMatchesFilters({
  state,
  onChange,
  scannersRun,
}: {
  state: AllMatchesFilterState;
  onChange: (next: AllMatchesFilterState) => void;
  scannersRun: number;
}) {
  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-start gap-x-8 gap-y-3">
        <label className="flex w-56 flex-col gap-1 text-xs" style={{ color: "var(--text-secondary)" }}>
          <span className="flex items-center justify-between">
            <span className="whitespace-nowrap">Min scanners matched</span>
            <Badge tone="up">
              {state.minMatched} / {scannersRun}
            </Badge>
          </span>
          <input
            type="range"
            min={1}
            max={scannersRun}
            step={1}
            value={state.minMatched}
            onChange={(e) => onChange({ ...state, minMatched: Number(e.target.value) })}
            className="w-full"
            style={{ accentColor: "var(--accent-up)" }}
          />
        </label>

        <div className="flex items-center gap-2">
          <span className="text-[11px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            OBV
          </span>
          {OBV_OPTIONS.map((opt) => (
            <Pill
              key={opt}
              label={opt}
              active={state.obv.has(opt)}
              onClick={() => onChange({ ...state, obv: toggle(state.obv, opt) })}
            />
          ))}
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Deliv trend
          </span>
          {DELIV_OPTIONS.map((opt) => (
            <Pill
              key={opt}
              label={opt}
              active={state.deliv.has(opt)}
              onClick={() => onChange({ ...state, deliv: toggle(state.deliv, opt) })}
            />
          ))}
        </div>
      </div>

      <div className="my-3 h-px" style={{ backgroundColor: "var(--border)" }} />

      <div className="flex flex-wrap items-start gap-x-8 gap-y-3">
        <label className="flex w-44 flex-col gap-1 text-xs" style={{ color: "var(--text-secondary)" }}>
          <span className="flex items-center justify-between">
            <span className="whitespace-nowrap">Min season win</span>
            <Badge tone="up">{state.minSeasonWin}%</Badge>
          </span>
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            value={state.minSeasonWin}
            onChange={(e) => onChange({ ...state, minSeasonWin: Number(e.target.value) })}
            className="w-full"
            style={{ accentColor: "var(--accent-up)" }}
          />
        </label>

        <label className="flex w-44 flex-col gap-1 text-xs" style={{ color: "var(--text-secondary)" }}>
          <span className="flex items-center justify-between">
            <span className="whitespace-nowrap">Min season ret</span>
            <Badge tone="up">
              {state.minSeasonRet >= 0 ? "+" : ""}
              {state.minSeasonRet}%
            </Badge>
          </span>
          <input
            type="range"
            min={-10}
            max={30}
            step={1}
            value={state.minSeasonRet}
            onChange={(e) => onChange({ ...state, minSeasonRet: Number(e.target.value) })}
            className="w-full"
            style={{ accentColor: "var(--accent-up)" }}
          />
        </label>
      </div>
    </div>
  );
}

export function applyAllMatchesFilters(rows: AllMatchesRow[], state: AllMatchesFilterState): AllMatchesRow[] {
  return rows.filter((r) => {
    if (r.matched_count < state.minMatched) return false;
    if (state.obv.size > 0 && !state.obv.has(r.obv_trend as Exclude<ObvTrend, "-">)) return false;
    if (state.deliv.size > 0 && !state.deliv.has(r.deliv_state as Exclude<DeliveryState, "-">)) return false;
    if (state.minSeasonWin > 0 && (r.seasonality_win_rate ?? -1) < state.minSeasonWin) return false;
    if (state.minSeasonRet > -10 && (r.seasonality_return ?? -999) < state.minSeasonRet) return false;
    return true;
  });
}
