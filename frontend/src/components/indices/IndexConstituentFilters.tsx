"use client";

import { Badge } from "@/components/ui/Badge";
import type { DeliveryState, ObvTrend } from "@/types/all-index";
import { rsiBand, type RsiBand } from "./indicesFormat";

export interface ConstituentFilterState {
  obv: Set<Exclude<ObvTrend, "-">>;
  deliv: Set<Exclude<DeliveryState, "-">>;
  rsiBand: Set<RsiBand>;
  sector: string | null;
  minSeasonWin: number;
  minSeasonRet: number;
}

export const DEFAULT_FILTER_STATE: ConstituentFilterState = {
  obv: new Set(),
  deliv: new Set(),
  rsiBand: new Set(),
  sector: null,
  minSeasonWin: 0,
  minSeasonRet: -10,
};

const OBV_OPTIONS: Exclude<ObvTrend, "-">[] = ["Rising", "Falling"];
const DELIV_OPTIONS: Exclude<DeliveryState, "-">[] = ["high", "mid", "low"];
const RSI_BAND_OPTIONS: { value: RsiBand; label: string }[] = [
  { value: "overbought", label: "Overbought >70" },
  { value: "oversold", label: "Oversold <30" },
  { value: "neutral", label: "Neutral" },
];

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

export function IndexConstituentFilters({
  state,
  onChange,
  availableSectors,
}: {
  state: ConstituentFilterState;
  onChange: (next: ConstituentFilterState) => void;
  availableSectors: string[];
}) {
  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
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

        <div className="flex items-center gap-2">
          <span className="text-[11px] uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            RSI
          </span>
          {RSI_BAND_OPTIONS.map((opt) => (
            <Pill
              key={opt.value}
              label={opt.label}
              active={state.rsiBand.has(opt.value)}
              onClick={() => onChange({ ...state, rsiBand: toggle(state.rsiBand, opt.value) })}
            />
          ))}
        </div>

        <label className="flex items-center gap-2 text-xs" style={{ color: "var(--text-secondary)" }}>
          Sector
          <select
            value={state.sector ?? ""}
            onChange={(e) => onChange({ ...state, sector: e.target.value || null })}
            className="rounded-md border px-2 py-1"
            style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text-primary)" }}
          >
            <option value="">All</option>
            {availableSectors.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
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

export function applyConstituentFilters<
  T extends {
    obv_trend: string;
    deliv_state: string;
    rsi: number | null;
    sector: string | null;
    seasonality_win_rate: number | null;
    seasonality_return: number | null;
  },
>(rows: T[], state: ConstituentFilterState): T[] {
  return rows.filter((r) => {
    if (state.obv.size > 0 && !state.obv.has(r.obv_trend as Exclude<ObvTrend, "-">)) return false;
    if (state.deliv.size > 0 && !state.deliv.has(r.deliv_state as Exclude<DeliveryState, "-">)) return false;
    if (state.rsiBand.size > 0) {
      const band = rsiBand(r.rsi);
      if (band === null || !state.rsiBand.has(band)) return false;
    }
    if (state.sector !== null && r.sector !== state.sector) return false;
    if (state.minSeasonWin > 0 && (r.seasonality_win_rate ?? -1) < state.minSeasonWin) return false;
    if (state.minSeasonRet > -10 && (r.seasonality_return ?? -999) < state.minSeasonRet) return false;
    return true;
  });
}
