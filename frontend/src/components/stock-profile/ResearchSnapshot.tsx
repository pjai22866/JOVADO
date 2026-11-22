"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { GlassCard } from "@/components/ui/GlassCard";
import { getCompanyDisclosures, getLiveChartQuote, type CompanyDisclosures } from "@/lib/api";
import { finite, quoteSession, rangePosition, snapshotMetrics, displayResearchDate, ownershipPeriod, simpleResearchSummary } from "@/lib/research-snapshot";
import { usePageVisibility } from "@/hooks/usePageVisibility";
import type { LiveChartQuote } from "@/types/chart-intelligence";
import type { MarketParticipation } from "@/types/stock-profile";
import type { ResearchTimeframeChart, SupplementalCompanyFacts } from "@/types/research-v2";

const number = (v: unknown, suffix = "") => { const n = finite(v); return n == null ? "Unavailable" : `${n.toLocaleString("en-IN", { maximumFractionDigits: 2 })}${suffix}`; };
const rupees = (v: unknown) => finite(v) == null ? "Unavailable" : `₹${number(v)}`;
const percent = (v: unknown) => finite(v) == null ? "Unavailable" : number(Number(v)*100, "%");

function Range({ title, low, high, price }: { title: string; low: number; high: number; price: number }) {
  const position = rangePosition(price, low, high);
  return <div className="space-y-2">
    <div className="flex flex-wrap justify-between gap-2 text-xs"><span style={{ color: "var(--text-secondary)" }}>{title}</span><span>{rupees(low)} — {rupees(high)}</span></div>
    <div className="relative h-2 rounded-full" style={{ background: "var(--border)" }}>
      {position != null && <span className="absolute top-1/2 h-3 w-3 -translate-y-1/2 rounded-full border-2" style={{ left: `clamp(6px, ${position}%, calc(100% - 6px))`, transform: "translate(-50%, -50%)", top: "50%", borderColor: "var(--surface)", background: "var(--accent-up-text)" }} />}
    </div>
  </div>;
}

export function ResearchSnapshot({ symbol, company, bars, participation }: { symbol: string; company: SupplementalCompanyFacts; bars: ResearchTimeframeChart["bars"]; participation: MarketParticipation | null }) {
  const visible = usePageVisibility();
  const [quote, setQuote] = useState<LiveChartQuote | null>(null);
  const [ownership, setOwnership] = useState<CompanyDisclosures | null>(null);
  const [ownershipError, setOwnershipError] = useState(false);
  const [clock, setClock] = useState(0);
  useEffect(() => {
    if (!visible) return;
    let active = true;
    const poll = () => { setClock(Date.now()); getLiveChartQuote(symbol, true).then(q => { if (active) setQuote(q); }).catch(() => { if (active) setQuote(null); }); };
    poll(); const interval = window.setInterval(poll, 30_000);
    getCompanyDisclosures(symbol).then(v => { if(active) { setOwnership(v); setOwnershipError(false); } }).catch(() => { if(active) setOwnershipError(true); });
    return () => { active = false; window.clearInterval(interval); };
  }, [symbol, visible]);
  const metrics = snapshotMetrics(bars);
  if (!metrics) return null;
  const session = quoteSession(quote, clock);
  // A retained older quote must never replace newer confirmed candle data.
  const useQuote = session != null && session.date >= metrics.latest.date.slice(0,10);
  const price = useQuote ? quote!.ltp! : metrics.close;
  const date = useQuote ? session!.date : metrics.latest.date.slice(0,10);
  const dayLow = useQuote && finite(quote?.low) != null ? quote!.low! : Number(metrics.latest.low);
  const dayHigh = useQuote && finite(quote?.high) != null ? quote!.high! : Number(metrics.latest.high);
  const high = Math.max(metrics.high, dayHigh), low = Math.min(metrics.low, dayLow);
  const change = useQuote ? quote?.change_pct ?? null : metrics.change;
  const previous = useQuote ? quote?.previous_close : metrics.previousClose;
  const opening = useQuote ? quote?.open : Number(metrics.latest.open);
  const promoter = ownership?.symbol === symbol && ownership.status === "READY" ? ownership.history[0] : null;
  const lower = useQuote ? finite(quote?.lower_circuit) : null;
  const upper = useQuote ? finite(quote?.upper_circuit) : null;
  const reference = useQuote ? finite(quote?.reference_price) : null;
  const bandBasis = reference != null && reference > 0 ? reference : finite(previous);
  const bandBasisLabel = reference != null && reference > 0 ? "reference" : "previous close";
  const bands = lower != null && upper != null && lower > 0 && upper > lower;
  const extraFields = [
    ["P/B", number(company.price_to_book, "×")],
    ["Forward P/E · estimate", number(company.forward_pe, "×")], ["PEG · estimate", number(company.peg_ratio, "×")],
    ["EV / EBITDA", number(company.enterprise_to_ebitda, "×")], ["Price / sales", number(company.price_to_sales, "×")],
    ["ROA", percent(company.return_on_assets)], ["ROE", percent(company.return_on_equity)],

  ];
  const previousHolding = ownership?.symbol === symbol ? ownership.history[1] : null;
  const holdingChange = promoter && previousHolding ? promoter.promoter_pct - previousHolding.promoter_pct : null;
  const primaryFields = [
    ["Market cap", company.market_cap == null ? "Unavailable" : `${rupees(company.market_cap/10_000_000)} Cr`],
    ["Promoter holding", promoter ? number(promoter.promoter_pct, "%") : "Unavailable"],
    ["P/E · trailing", number(company.trailing_pe, "×")],
    ["Debt / equity", number(company.debt_to_equity, "×")],
    ["Dividend yield", number(company.dividend_yield, "%")],
  ];
  const volumeDate = participation?.price_data_as_of;
  const volumeRatio = finite(participation?.delivery.regular_volume_ratio);
  const sameVolumeSession = date === volumeDate;
  const rawBand = bands && bandBasis && bandBasis > 0 ? [(lower!/bandBasis-1)*100, (upper!/bandBasis-1)*100] : null;
  const symmetricBand = rawBand && Math.abs(Math.abs(rawBand[0])-Math.abs(rawBand[1])) < 0.1;
  const summary = simpleResearchSummary(change, sameVolumeSession ? volumeRatio : null, rangePosition(price,dayLow,dayHigh));
  const summaryDate = displayResearchDate(date);
  const business = company.business_summary?.trim();
  const sentences = business?.match(/[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$/g) ?? [];
  const excerpt = sentences.slice(0,2).join(" ").trim() || business;
  const shortBusiness = excerpt && excerpt.length > 180 ? `${excerpt.slice(0,180).replace(/\s+\S*$/, "")}…` : excerpt;
  return <GlassCard>
    <div className="grid gap-5 lg:grid-cols-[1.15fr_1fr]">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest" style={{ color: "var(--accent-up-text)" }}>Stock research · NSE</p>
        <h1 className="mt-1 font-[family-name:var(--font-heading)] text-2xl font-semibold">{company.name || symbol}</h1>
        <p className="mt-1 text-sm" style={{ color: "var(--text-primary)" }}>{symbol} · {[company.sector, company.industry].filter(Boolean).join(" / ") || "Industry unavailable"}</p>
        <div className="mt-3 flex flex-wrap items-baseline gap-3"><strong className="text-3xl tabular-nums">{rupees(price)}</strong><span style={{ color: change == null ? "var(--text-secondary)" : change >= 0 ? "var(--accent-up-text)" : "var(--down-text)" }}>{change == null ? "Change unavailable" : `${change >= 0 ? "+" : ""}${number(change, "%")}`}</span></div>
        <p className="mt-1 text-xs" style={{ color: "var(--text-primary)" }}>{useQuote && session!.isLive ? "Live quote" : useQuote ? "Last traded quote" : "Confirmed close"} · {summaryDate}{useQuote ? ` · ${new Date(session!.traded).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })} IST` : ""}</p>
      </div>
      <div className="space-y-4">
        <Range title={`Day range · ${summaryDate}`} low={dayLow} high={dayHigh} price={price} />
        <Range title={metrics.fullYear ? "52-week range" : "Available history range"} low={low} high={high} price={price} />
        <div className="flex flex-wrap justify-between gap-3 text-xs"><span>Above low <strong>{low>0 ? number((price/low-1)*100, "%") : "—"}</strong></span><span>Below high <strong>{high>0 ? number((1-price/high)*100, "%") : "—"}</strong></span><span>Position <strong>{number(rangePosition(price,low,high), "%")}</strong></span></div>
      </div>
    </div>
    <div className="mt-4 grid grid-cols-2 gap-x-5 gap-y-3 border-y py-3 text-sm sm:grid-cols-3 lg:grid-cols-7" style={{ borderColor: "var(--border)" }}>
      {[["Open", rupees(opening)], ["Previous close", rupees(previous)], ["Price band", symmetricBand ? `≈ ±${Math.abs(rawBand![1]).toFixed(1)}%` : rawBand ? `${number(rawBand[0], "%")} / ${number(rawBand[1], "%")}` : "Unavailable"], ["Lower band", bands ? rupees(lower) : "Unavailable"], ["Upper band", bands ? rupees(upper) : "Unavailable"], ["Daily volatility", number(metrics.dailyVol, "%")], ["Annualised volatility", number(metrics.annualVol, "%")]].map(([label,value])=><Metric key={label} label={label} value={value} />)}
    </div>
    <div className="mt-4 border-l-2 pl-3" style={{ borderColor: "var(--accent-up-text)" }}>
      <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-xs font-semibold uppercase tracking-widest" style={{ color: "var(--accent-up-text)" }}>Today in one line</h2><span className="text-xs">{summaryDate}</span></div>
      <p className="mt-1 text-sm leading-6">{summary}</p>
      {!sameVolumeSession && volumeDate && <p className="mt-1 text-xs">Traded Volume vs 20D ({displayResearchDate(volumeDate)}) · {number(volumeRatio, "×")}</p>}
    </div>
    <div className="mt-4 grid grid-cols-2 gap-x-5 gap-y-3 sm:grid-cols-3 lg:grid-cols-5">{primaryFields.map(([label,value])=><div key={label}><Metric label={label} value={value} />{label === "Promoter holding" && <p className="mt-1 text-xs" style={{ color: holdingChange != null && holdingChange < 0 ? "var(--warning-text)" : "var(--text-primary)" }}>{promoter ? displayResearchDate(promoter.date) : ownershipError ? "Could not load NSE disclosures" : ownership?.reason ?? "Loading NSE filings…"}{holdingChange != null && previousHolding ? ` · ${holdingChange > 0 ? "+" : ""}${number(holdingChange)} pp since ${displayResearchDate(previousHolding.date)}` : ""}</p>}</div>)}</div>
    <div className="mt-4 flex flex-wrap items-start justify-between gap-3 border-t pt-3" style={{ borderColor: "var(--border)" }}>
      <details className="min-w-0 flex-1 text-sm"><summary className="min-h-11 py-2" style={{ color: "var(--accent-up-text)" }}>More financial metrics</summary><div className="grid grid-cols-2 gap-4 py-3 sm:grid-cols-4">{extraFields.map(([label,value])=><Metric key={label} label={label} value={value} />)}</div></details>
      <Link className="inline-flex min-h-11 items-center text-sm font-semibold" style={{ color: "var(--accent-up-text)" }} href={`/trend-analyzer?symbol=${encodeURIComponent(symbol)}`}>Open Technical Analyzer →</Link>
    </div>
    <div className="grid gap-x-6 border-t md:grid-cols-3" style={{ borderColor: "var(--border)" }}>
      <details className="min-w-0 py-2 text-sm"><summary className="min-h-11 py-2 font-semibold" style={{ color: "var(--accent-up-text)" }}>About company</summary>
        {shortBusiness ? <p className="mt-2 leading-6">{shortBusiness}</p> : <p className="mt-2">Business summary not provided by source.</p>}
        {business && shortBusiness !== business && <details className="mt-2"><summary className="min-h-11 py-2" style={{ color: "var(--accent-up-text)" }}>Read full company profile</summary><p className="mt-2 leading-6">{business}</p></details>}
      </details>
      <details className="min-w-0 py-2 text-sm"><summary className="min-h-11 py-2 font-semibold" style={{ color: "var(--accent-up-text)" }}>Financials & ownership</summary>
        <p className="mt-2 text-xs">Financial period: {displayResearchDate(company.financial_period_end)}. Growth comparison dates are not supplied by the provider; these figures are not labelled QoQ or YoY.</p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2"><Metric label="Revenue growth · provider" value={percent(company.revenue_growth)} /><Metric label="Earnings growth · provider" value={percent(company.earnings_growth)} /><Metric label="Operating cash flow" value={rupees(company.operating_cash_flow)} /><Metric label="Free cash flow" value={rupees(company.free_cash_flow)} /></div>
        <h3 className="mt-5 font-semibold">Promoter holding</h3>
        {promoter ? <><p className="mt-1">{number(promoter.promoter_pct, "%")} · {displayResearchDate(promoter.date)}</p>{previousHolding && holdingChange != null && <p className="mt-1 text-xs">Previously {number(previousHolding.promoter_pct, "%")} ({displayResearchDate(previousHolding.date)}); {holdingChange < 0 ? "decrease" : holdingChange > 0 ? "increase" : "change"} of {number(Math.abs(holdingChange))} percentage points. Ownership change alone does not establish a buy or sale.</p>}<OwnershipTrend rows={ownership!.history} /></> : <p className="mt-2">{ownershipError ? "Could not load NSE disclosures." : ownership?.reason ?? "Loading official NSE disclosures…"}</p>}
      </details>
      <details className="min-w-0 py-2 text-sm"><summary className="min-h-11 py-2 font-semibold" style={{ color: "var(--accent-up-text)" }}>Sources & calculations</summary>
        <p className="mt-2 leading-6">Company ratios: Yahoo Finance. Retrieved {displayResearchDate(company.retrieved_at)}{company.retrieved_at ? `, ${new Date(company.retrieved_at).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })} IST` : ""}. Estimates are separate from reported figures. Unavailable means the source did not supply a usable value.</p>
        <p className="mt-3 leading-6">Ownership: official NSE shareholding filings; reporting dates appear beside holdings. Interim filings are distinguished from quarter-end reports.</p>
        <p className="mt-3 leading-6">Ownership coverage here is promoter holding. Separate FII/DII holdings, pledge and insider transaction data have not been verified for this view.</p>
        <p className="mt-3 leading-6">Daily volatility: sample standard deviation of 20 completed daily log returns, through {displayResearchDate(metrics.latest.date)}. Annualised volatility = daily volatility × √252; it is not a forecast.</p>
        <p className="mt-3 leading-6">Traded Volume vs 20D uses NSE cash-market daily data and compares that completed price session with its fixed prior 20 regular sessions. Missing sessions remain Pending. Range position is descriptive. Bands are broker-quoted limits; displayed percentages use {bandBasisLabel}. Approximate symmetric percentages are rounded to one decimal; exact limits are retained.</p>
      </details>
    </div>
  </GlassCard>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><p className="text-xs" style={{ color: "var(--text-primary)" }}>{label}</p><p className="mt-1 text-sm font-semibold tabular-nums">{value === "Unavailable" ? "—" : value}</p>{value === "Unavailable" && <p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Not provided by source</p>}</div>;
}

function OwnershipTrend({ rows }: { rows: CompanyDisclosures["history"] }) {
  const ordered = rows.slice().reverse();
  const values = ordered.map(row => row.promoter_pct);
  const minimum = Math.max(0, Math.floor(Math.min(...values)-2));
  const maximum = Math.min(100, Math.ceil(Math.max(...values)+2));
  const span = maximum-minimum || 1;
  const first = Date.parse(ordered[0].date), last = Date.parse(ordered.at(-1)!.date);
  const x = (date: string) => 36+(last===first ? 114 : (Date.parse(date)-first)/(last-first)*228);
  const y = (value: number) => 20+(maximum-value)/span*90;
  return <div className="mt-3">
    <svg className="w-full" viewBox="0 0 300 145" role="img" aria-label={`Promoter holding from ${displayResearchDate(ordered[0].date)} to ${displayResearchDate(ordered.at(-1)!.date)}. Full dated values in the table below.`}>
      <text x="0" y="24" fontSize="12" fill="currentColor">{maximum}%</text><text x="0" y="114" fontSize="12" fill="currentColor">{minimum}%</text>
      <path d="M36 20H270 M36 110H270" stroke="var(--border)" fill="none" />
      <polyline points={ordered.map(row=>`${x(row.date)},${y(row.promoter_pct)}`).join(" ")} fill="none" stroke="var(--accent-up-text)" strokeWidth="2" />
      {ordered.map(row=>ownershipPeriod(row.date)==="Quarter-end" ? <circle key={row.date} cx={x(row.date)} cy={y(row.promoter_pct)} r="3" fill="var(--accent-up-text)" /> : <rect key={row.date} x={x(row.date)-3} y={y(row.promoter_pct)-3} width="6" height="6" fill="var(--warning-text)" />)}
      <text x="36" y="138" fontSize="12" fill="currentColor">{displayResearchDate(ordered[0].date)}</text><text x="270" y="138" textAnchor="end" fontSize="12" fill="currentColor">{displayResearchDate(ordered.at(-1)!.date)}</text>
    </svg>
    <p className="text-xs">● Quarter-end · ■ Interim filing</p>
    <details className="mt-2"><summary className="min-h-11 py-2" style={{ color: "var(--accent-up-text)" }}>All ownership filings</summary>
      <table className="mt-2 w-full text-left text-xs"><caption className="mb-2 text-left">Official NSE reporting dates</caption><thead><tr><th className="py-2 pr-2 font-semibold">Date</th><th className="py-2 pr-2 font-semibold">Promoter</th><th className="py-2 font-semibold">Period</th></tr></thead><tbody>{rows.map(row=><tr key={row.date} className="border-t" style={{ borderColor: "var(--border)" }}><td className="py-2 pr-2">{displayResearchDate(row.date)}</td><td className="py-2 pr-2 tabular-nums">{number(row.promoter_pct, "%")}</td><td className="py-2">{ownershipPeriod(row.date)}</td></tr>)}</tbody></table>
    </details>
  </div>;
}
