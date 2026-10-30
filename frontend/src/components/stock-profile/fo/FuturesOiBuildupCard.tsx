import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { FoBuildupSignal, FoFuturesBuildup } from "@/types/stock-profile";

const SIGNAL_LABEL: Record<FoBuildupSignal, string> = {
  LONG_BUILDUP: "Long Buildup",
  SHORT_BUILDUP: "Short Buildup",
  SHORT_COVERING: "Short Covering",
  LONG_UNWINDING: "Long Unwinding",
  NEUTRAL: "Neutral",
  MIXED: "Mixed",
  NO_MATERIAL_CHANGE: "No material change",
};

const SIGNAL_TONE: Record<FoBuildupSignal, BadgeTone> = {
  LONG_BUILDUP: "up",
  SHORT_BUILDUP: "down",
  SHORT_COVERING: "dim",
  LONG_UNWINDING: "dim",
  NEUTRAL: "neutral",
  MIXED: "neutral",
  NO_MATERIAL_CHANGE: "neutral",
};

function KpiCell({ label, value, sub, color }: { label: string; value: React.ReactNode; sub?: string; color?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {label}
      </div>
      <div className="mt-1 text-lg font-semibold" style={{ color: color ?? "var(--text-primary)" }}>
        {value}
      </div>
      {sub && (
        <div className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
          {sub}
        </div>
      )}
    </div>
  );
}

export function FuturesOiBuildupCard({ data, showSignal = true }: { data: FoFuturesBuildup; showSignal?: boolean }) {
  if (!data.available || !data.signal) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        {data.reason || "No verified futures comparison for the latest imported session."}
      </p>
    );
  }

  const priceColor = (data.price_change_pct ?? 0) >= 0 ? "var(--accent-up-text)" : "var(--down-text)";
  const oiColor = (data.oi_change_pct ?? 0) >= 0 ? "var(--accent-up-text)" : "var(--down-text)";

  return (
    <div>
      <div className={`grid grid-cols-2 gap-4 ${showSignal ? "sm:grid-cols-4" : "sm:grid-cols-3"}`}>
        {showSignal && (
          <KpiCell label="Positioning" value={<Badge tone={SIGNAL_TONE[data.signal]}>{SIGNAL_LABEL[data.signal]}</Badge>} sub={data.interpretation} />
        )}
        <KpiCell
          label="Price Δ"
          value={`${(data.price_change_pct ?? 0) >= 0 ? "+" : ""}${(data.price_change_pct ?? 0).toFixed(2)}%`}
          color={priceColor}
        />
        <KpiCell
          label="OI Δ"
          value={`${(data.oi_change_pct ?? 0) >= 0 ? "+" : ""}${(data.oi_change_pct ?? 0).toFixed(2)}%`}
          sub={data.oi !== undefined ? `OI: ${data.oi.toLocaleString("en-IN")}` : undefined}
          color={oiColor}
        />
        <KpiCell label="Volume" value={data.volume ? data.volume.toLocaleString("en-IN") : "—"} sub="latest imported session" />
      </div>

      {data.expiries && data.expiries.length > 1 && (
        <div className="mt-4 overflow-x-auto rounded-xl border" style={{ borderColor: "var(--border)" }}>
          <table className="w-full min-w-[420px] border-collapse text-sm">
            <thead>
              <tr style={{ backgroundColor: "var(--accent-dim)" }}>
                {["Expiry", "Close", "OI", "Chg OI", "Volume"].map((h) => (
                  <th key={h} className="px-3 py-2 text-left text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.expiries.map((e) => (
                <tr key={e.expiry}>
                  <td className="border-t px-3 py-2" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                    {e.expiry}
                  </td>
                  <td className="border-t px-3 py-2 tabular-nums" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                    {e.close !== null ? `₹${e.close.toFixed(2)}` : "—"}
                  </td>
                  <td className="border-t px-3 py-2 tabular-nums" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                    {e.oi !== null ? e.oi.toLocaleString("en-IN") : "—"}
                  </td>
                  <td
                    className="border-t px-3 py-2 tabular-nums"
                    style={{ borderColor: "var(--border)", color: e.chg_oi !== null && e.chg_oi >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}
                  >
                    {e.chg_oi !== null ? `${e.chg_oi >= 0 ? "+" : ""}${e.chg_oi.toLocaleString("en-IN")}` : "—"}
                  </td>
                  <td className="border-t px-3 py-2 tabular-nums" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>
                    {e.volume !== null ? e.volume.toLocaleString("en-IN") : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
