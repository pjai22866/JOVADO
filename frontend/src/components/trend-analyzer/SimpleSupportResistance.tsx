"use client";

import type { CanonicalResearchReport, ResearchTimeframe, SimpleSupportResistanceZone } from "@/types/research-v2";
import { simpleFrame } from "@/lib/simple-support-resistance";
import { GlassCard } from "@/components/ui/GlassCard";

const frames: Array<[ResearchTimeframe, string]> = [["M", "Monthly"], ["W", "Weekly"], ["D", "Daily"], ["1H", "1 hour"], ["15m", "15 minutes"]];
const money = (value: string) => Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const band = (zone: SimpleSupportResistanceZone) => `₹${money(zone.lower)} – ₹${money(zone.upper)}`;

export function SimpleSupportResistance({ report, onViewChart }: { report: CanonicalResearchReport; onViewChart: (frame: ResearchTimeframe) => void }) {
  const source = report.simple_support_resistance;
  return <section aria-labelledby="simple-sr-title" className="space-y-4">
    <div><h2 id="simple-sr-title" className="text-xl font-semibold">Support &amp; resistance</h2>
      <p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Your nearest buying-interest and selling-interest zones, from monthly to intraday. Wait for price to react; a zone alone is not an entry.</p>
    </div>
    {!source && <p role="status">Refresh analysis to load the support and resistance zones.</p>}
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">{frames.map(([timeframe, label]) => {
      const frame = simpleFrame(report, timeframe);
      const ready = frame?.status === "READY";
      const support = ready ? frame.support : null;
      const resistance = ready ? frame.resistance : null;
      const inside = frame?.last_close && [support, resistance].find(zone => zone && Number(frame.last_close) >= Number(zone.lower) && Number(frame.last_close) <= Number(zone.upper));
      return <GlassCard key={timeframe} className="!p-4 flex flex-col gap-4">
        <div className="flex justify-between gap-2"><h3 className="font-semibold">{label}</h3><span className="text-xs" style={{ color: "var(--text-secondary)" }}>{timeframe}</span></div>
        <div><p className="text-xs font-semibold" style={{ color: "var(--accent-up)" }}>SUPPORT · BUYING INTEREST</p><p className="mt-1 text-sm font-semibold">{support ? band(support) : "Not established"}</p>{support?.state === "FLIPPED" && <p className="text-xs mt-1">Previous resistance · retest held</p>}</div>
        <div><p className="text-xs font-semibold" style={{ color: "var(--accent-down)" }}>RESISTANCE · SELLING INTEREST</p><p className="mt-1 text-sm font-semibold">{resistance ? band(resistance) : "Not established"}</p>{resistance?.state === "FLIPPED" && <p className="text-xs mt-1">Previous support · retest held</p>}</div>
        <p className="text-xs leading-relaxed" style={{ color: "var(--text-secondary)" }}>{!ready ? "Current confirmed history unavailable." : inside ? `Price is inside ${inside.role.toLowerCase()}. Wait for a reaction or a clear close beyond it.` : support && resistance ? "Price is between the zones. Watch the next test." : frame?.reason ?? "Waiting for repeated turning points."}</p>
        <div className="mt-auto"><button type="button" className="min-h-11 w-full rounded-lg border px-3 text-sm font-medium" style={{ borderColor: "var(--border)" }} onClick={() => onViewChart(timeframe)}>View {timeframe} chart</button>
        {frame?.confirmed_through && <p className="mt-2 text-xs" style={{ color: "var(--text-secondary)" }}>Last close: {new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(frame.confirmed_through))}</p>}</div>
      </GlassCard>;
    })}</div>
  </section>;
}
