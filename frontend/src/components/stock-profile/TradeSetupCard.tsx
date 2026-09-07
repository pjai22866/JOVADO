"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { DecisionBox } from "./DecisionBox";
import type { IntradayActionLevels, TradeSetup, TradeSetups, Verdict } from "@/types/stock-profile";

// Ported from tabs/stock_profile.py lines 2251-2354 (Trade Plans). Real
// holding-period labels and T1/T2/T3 book/trail percentages, taken
// verbatim from the old dashboard rather than invented.
const TYPE_LABELS: Record<string, string> = {
  swing: "Swing (2-10 days)",
  positional: "Positional (2-6 weeks)",
  reversal: "Reversal",
  intraday: "Intraday Setup (tomorrow)",
};

const FIT_LABEL: Record<string, string> = {
  BEST_FIT: "Best fit",
  GOOD_FIT: "Good fit",
  MODERATE_FIT: "Moderate fit",
};

const TARGETS = [
  { key: "T1", mult: 1.0, rr: "1:1", widthPct: 33, action: "Book 40%", color: "var(--accent-up)" },
  { key: "T2", mult: 2.5, rr: "2.5:1", widthPct: 60, action: "Book 35%", color: "var(--accent)" },
  { key: "T3", mult: 4.0, rr: "4:1", widthPct: 90, action: "Trail 25%", color: "var(--accent-peak)" },
] as const;

const SETUP_TYPES = ["swing", "positional", "reversal", "intraday"] as const;

function isUsable(setup: TradeSetup | undefined): setup is TradeSetup {
  return !!setup && setup.fit !== "NOT_SUITABLE" && setup.fit !== "REJECTED";
}

function SetupPanel({ setup, isBest }: { setup: TradeSetup; isBest: boolean }) {
  const [rulesOpen, setRulesOpen] = useState(false);
  const entry = setup.entry ?? 0;
  const stop = setup.stop ?? 0;
  const risk = Math.abs(entry - stop);
  const riskPct = entry > 0 ? Math.round((risk / entry) * 1000) / 10 : 0;
  const sign = setup.direction === "SELL" ? -1 : 1;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
          {TYPE_LABELS[setup.type.toLowerCase()] ?? setup.type}
        </span>
        <div className="flex gap-1.5">
          {isBest && <Badge tone="up">★ Best fit</Badge>}
          <Badge tone="neutral">{FIT_LABEL[setup.fit] ?? setup.fit}</Badge>
          {setup.rr !== null && <Badge tone="neutral">R:R 1:{setup.rr}</Badge>}
        </div>
      </div>

      <div className="grid grid-cols-3 gap-2">
        <div className="rounded-lg p-2.5" style={{ backgroundColor: "var(--accent-dim)" }}>
          <div className="text-[9px] uppercase" style={{ color: "var(--text-secondary)" }}>
            Entry
          </div>
          <div className="mt-0.5 text-sm font-medium" style={{ color: "var(--text-primary)" }}>
            ₹{entry.toFixed(2)}
          </div>
        </div>
        <div className="rounded-lg p-2.5" style={{ backgroundColor: "var(--accent-dim)" }}>
          <div className="text-[9px] uppercase" style={{ color: "var(--text-secondary)" }}>
            Stop loss
          </div>
          <div className="mt-0.5 text-sm font-medium" style={{ color: "var(--down-text)" }}>
            ₹{stop.toFixed(2)}
          </div>
        </div>
        <div className="rounded-lg p-2.5" style={{ backgroundColor: "var(--accent-dim)" }}>
          <div className="text-[9px] uppercase" style={{ color: "var(--text-secondary)" }}>
            Risk / share
          </div>
          <div className="mt-0.5 text-sm font-medium" style={{ color: "var(--text-primary)" }}>
            ₹{risk.toFixed(2)}
          </div>
          <div className="text-[9px]" style={{ color: "var(--text-secondary)" }}>
            {riskPct}% of entry
          </div>
        </div>
      </div>

      <div className="mt-3 space-y-1.5">
        {TARGETS.map((t) => {
          const target = entry ? Math.round((entry + sign * risk * t.mult) * 100) / 100 : null;
          return (
            <div key={t.key} className="flex items-center gap-2 text-xs">
              <span className="w-6 font-medium" style={{ color: "var(--text-secondary)" }}>
                {t.key}
              </span>
              <span className="w-16 font-medium" style={{ color: "var(--text-primary)" }}>
                {target !== null ? `₹${target.toFixed(0)}` : "—"}
              </span>
              <div className="h-1.5 flex-1 overflow-hidden rounded-full" style={{ backgroundColor: "var(--border)" }}>
                <div className="h-full rounded-full" style={{ width: `${t.widthPct}%`, backgroundColor: t.color }} />
              </div>
              <span className="w-10 text-right" style={{ color: "var(--text-secondary)" }}>
                {t.rr}
              </span>
              <span className="w-16 text-right font-medium" style={{ color: t.color }}>
                {t.action}
              </span>
            </div>
          );
        })}
      </div>

      <button
        type="button"
        onClick={() => setRulesOpen((v) => !v)}
        className="mt-3 text-xs font-medium"
        style={{ color: "var(--text-secondary)" }}
      >
        {rulesOpen ? "▾" : "▸"} Rules ({setup.rules_passed.length} passed, {setup.rules_failed.length} failed)
      </button>
      {rulesOpen && (
        <ul className="mt-2 space-y-1 text-xs">
          {setup.rules_passed.map((r, i) => (
            <li key={`p${i}`} style={{ color: "var(--accent-up-text)" }}>
              {r}
            </li>
          ))}
          {setup.rules_failed.map((r, i) => (
            <li key={`f${i}`} style={{ color: "var(--down-text)" }}>
              {r}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function TradeSetupCard({
  verdict,
  price,
  intradayLevels,
}: {
  verdict: Verdict | null;
  price: number;
  intradayLevels?: IntradayActionLevels;
}) {
  const setups: TradeSetups | undefined = verdict?.trade_setups;
  const usableTypes = SETUP_TYPES.filter((t) => isUsable(setups?.[t]));
  const bestFit = setups?.best_fit?.toLowerCase();
  const defaultType = usableTypes.includes((bestFit as (typeof SETUP_TYPES)[number]) ?? "swing")
    ? (bestFit as (typeof SETUP_TYPES)[number])
    : usableTypes[0];

  const [selected, setSelected] = useState<(typeof SETUP_TYPES)[number] | undefined>(defaultType);
  const activeType = selected && usableTypes.includes(selected) ? selected : usableTypes[0];
  const activeSetup = activeType ? setups?.[activeType] : undefined;

  return (
    <div>
      <div className="flex items-center justify-between">
        <h3 className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
          Trade setup
        </h3>
        <span className="cursor-not-allowed text-xs" style={{ color: "var(--text-secondary)" }} title="Coming soon">
          View details &gt;
        </span>
      </div>

      {!verdict ? (
        <p className="mt-3 text-sm" style={{ color: "var(--text-secondary)" }}>
          Not enough price history yet for Smart Engine analysis.
        </p>
      ) : (
        <>
          <div className="mt-4">
            <DecisionBox verdict={verdict} price={price} intradayLevels={intradayLevels} />
          </div>

          <div className="mt-5 border-t pt-4" style={{ borderColor: "var(--border)" }}>
        <div className="mb-3 flex flex-wrap gap-1.5">
          {SETUP_TYPES.map((t) => {
            const usable = usableTypes.includes(t);
            const active = t === activeType;
            return (
              <button
                key={t}
                type="button"
                disabled={!usable}
                onClick={() => setSelected(t)}
                title={usable ? undefined : "Not suitable right now"}
                className="rounded-full px-3 py-1 text-xs font-medium"
                style={{
                  backgroundColor: active ? "var(--accent-dim)" : "transparent",
                  color: active ? "var(--accent-up-text)" : usable ? "var(--text-secondary)" : "var(--text-secondary)",
                  opacity: usable ? 1 : 0.4,
                  cursor: usable ? "pointer" : "not-allowed",
                }}
              >
                {t.charAt(0).toUpperCase() + t.slice(1)}
              </button>
            );
          })}
        </div>

            {activeSetup ? (
              <SetupPanel setup={activeSetup} isBest={activeType === bestFit} />
            ) : (
              <div className="rounded-lg p-4 text-center" style={{ backgroundColor: "var(--down-tint-bg)" }}>
                <div className="text-sm font-medium" style={{ color: "var(--down-text)" }}>
                  No suitable trade setup found
                </div>
                <div className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                  Red flags outweigh green flags. Wait for better conditions.
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
