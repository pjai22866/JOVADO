import type { ReactNode } from "react";
import { GlassCard } from "@/components/ui/GlassCard";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type {
  CheckStatus,
  Confidence,
  LiquiditySweepEvent,
  LiquiditySweepsCheck,
  MarketStructureStatus,
  OrderBlock,
  OrderBlocksCheck,
  PremiumDiscountStatus,
  PriceLocationCheck,
  PriceLocationStatus,
  ReactionCategory,
  SrProximityCheck,
  SrTouchStats,
  TimeframeSignalType,
  TimeframeSummaryCheck,
  TrendAnalysisResponse,
  TrendTimeframe,
} from "@/types/trend-analyzer";

const TIMEFRAME_LABELS: Record<TrendTimeframe, string> = {
  "15m": "15m",
  "1h": "1H",
  "1d": "1D",
  "1w": "1W",
  "1m": "1M",
};
const TIMEFRAME_ORDER: TrendTimeframe[] = ["15m", "1h", "1d", "1w", "1m"];

const CHECK_LABELS: { key: "sr_proximity" | "consolidation" | "volume" | "adx" | "rsi_room" | "velocity"; label: string }[] = [
  { key: "sr_proximity", label: "S/R proximity" },
  { key: "consolidation", label: "Consolidation" },
  { key: "volume", label: "Volume" },
  { key: "adx", label: "ADX" },
  { key: "rsi_room", label: "RSI" },
  { key: "velocity", label: "Velocity" },
];

function statusTone(status: CheckStatus): BadgeTone {
  if (status === "healthy") return "up";
  if (status === "unhealthy") return "down";
  if (status === "insufficient" || status === "not_applicable") return "dim";
  return "neutral";
}

// not_applicable (index Volume, 2026-08-22) reads as "N/A", not the raw
// enum value -- and deliberately not the same word as "insufficient"
// even though they share a tone: insufficient means "couldn't compute,
// try again with more data", not_applicable means "this check doesn't
// exist for this instrument", a different message entirely.
function statusLabel(status: CheckStatus): string {
  return status === "not_applicable" ? "N/A" : status;
}

function verdictTone(overall: string): BadgeTone {
  if (overall === "ready") return "up";
  if (overall === "insufficient_data") return "dim";
  return "neutral";
}

function verdictLabel(overall: string): string {
  if (overall === "ready") return "Ready";
  if (overall === "insufficient_data") return "No data";
  return "Not ready";
}

// Anything short of "proven" gets a visible badge here, not just a
// tooltip -- per the explicit "flag it visibly, don't present as
// settled" instruction these thresholds were built under (see
// trend_analyzer.py's own module docstring for the full provenance of
// every number). "n/a" (a genuinely unavailable timeframe) shows nothing
// -- there's no threshold being applied at all in that case.
function ConfidenceFlag({ confidence }: { confidence: Confidence }) {
  if (confidence === "proven" || confidence === "n/a") return null;
  const label = confidence === "extrapolated" ? "extrapolated — needs validation" : "new — needs validation";
  return (
    <span className="text-[9px]" style={{ color: "var(--down-text)" }}>
      ⚠ {label}
    </span>
  );
}

// confidenceNode lets sr_proximity replace the plain warning-only flag
// with a combined confidence + tolerance footnote (approved mockup,
// 2026-08-23) -- every other check keeps the default ConfidenceFlag.
// tone/statusText (2026-08-24, Market Structure) let a check override
// the default CheckStatus-based badge entirely -- Market Structure's
// own vocabulary (bullish/bearish/transitional/insufficient) has no
// natural healthy/neutral mapping, same reasoning its own backend
// section header gives for why it isn't folded into the generic
// CheckStatus enum. `check` is typed loosely (not TrendCheck) so both
// the generic checks and Market Structure's own shape satisfy it.
function CheckRow({
  label,
  check,
  extra,
  confidenceNode,
  tone,
  statusText,
}: {
  label: string;
  check: { status: string; detail: string; confidence: Confidence };
  extra?: ReactNode;
  confidenceNode?: ReactNode;
  tone?: BadgeTone;
  statusText?: string;
}) {
  return (
    <div className="flex flex-col gap-0.5 py-1.5" style={{ borderTop: "1px solid var(--border)" }}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
          {label}
        </span>
        <Badge tone={tone ?? statusTone(check.status as CheckStatus)}>{statusText ?? statusLabel(check.status as CheckStatus)}</Badge>
      </div>
      <p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
        {check.detail}
      </p>
      {extra}
      {confidenceNode ?? <ConfidenceFlag confidence={check.confidence} />}
    </div>
  );
}

// Market Structure (2026-08-24, approved mockup) -- its own badge-tone
// mapping, distinct from statusTone's healthy/neutral/unhealthy scale:
// bullish/bearish map to the same up/down tones the rest of the grid
// already uses for directional favorability, transitional gets its own
// "warning" amber tone (new, see Badge.tsx/globals.css) rather than
// overloading "neutral" grey -- a transitional structure is a distinct,
// worth-noticing state, not merely "nothing to report" the way a
// neutral RSI/ADX reading is.
function marketStructureTone(status: MarketStructureStatus): BadgeTone {
  if (status === "bullish") return "up";
  if (status === "bearish") return "down";
  if (status === "transitional") return "warning";
  return "dim";
}

// Price Location (2026-08-24, approved mockup with one refinement) --
// AT_/NEAR_SUPPORT and BREAKOUT are favorable-for-longs, so "up"; AT_/
// NEAR_RESISTANCE and BREAKDOWN are the mirror, so "down". The mockup's
// original proposal grouped MID_RANGE with RETEST under "warning", but
// they're not the same kind of state: RETEST is an active, worth-
// watching event -- same semantic space as Timeframe Summary's own
// PULLBACK_WATCH/REVERSAL_WATCH, which got amber there -- while
// MID_RANGE means "nothing notable is happening", the same space as
// Timeframe Summary's WAIT, which got neutral grey. Split accordingly
// rather than forcing both into one tone.
function priceLocationTone(status: PriceLocationStatus): BadgeTone {
  if (status === "AT_SUPPORT" || status === "NEAR_SUPPORT" || status === "BREAKOUT") return "up";
  if (status === "AT_RESISTANCE" || status === "NEAR_RESISTANCE" || status === "BREAKDOWN") return "down";
  if (status === "RETEST") return "warning";
  if (status === "MID_RANGE") return "neutral";
  return "dim";
}

// Three small annotation chips (approved mockup) -- muted/neutral style
// regardless of value, deliberately NOT tone-colored like the main
// status Badge above them: these are supporting metadata (what Price
// Location's own rollup already found), not a second favorability
// judgment competing with the row's own badge. Omitted entirely on the
// "insufficient" branch, same convention as every other check's extras.
function PriceLocationChips({ check }: { check: PriceLocationCheck }) {
  if (check.status === "insufficient") return null;
  const pd = check.premium_discount === "premium" ? "Premium" : check.premium_discount === "discount" ? "Discount" : "N/A";
  const ob = check.inside_order_block === "bullish" ? "Bullish OB" : check.inside_order_block === "bearish" ? "Bearish OB" : "No OB";
  const sweep = check.recent_sweep === "bullish" ? "Bullish sweep" : check.recent_sweep === "bearish" ? "Bearish sweep" : "No sweep";
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {[pd, ob, sweep].map((label) => (
        <span
          key={label}
          className="rounded px-1.5 py-0.5 text-[9px]"
          style={{ backgroundColor: "color-mix(in srgb, var(--text-secondary) 12%, transparent)", color: "var(--text-secondary)" }}
        >
          {label}
        </span>
      ))}
    </div>
  );
}

// tolerance_pct (2026-08-23): an internal mechanism parameter (how wide
// the ATR-adaptive zone-matching band is), not a market observation --
// shown as a muted footnote alongside the confidence warning rather than
// in the main detail/Buy-Sell lines. Always rendered when available,
// independent of confidence -- a "proven" timeframe still has a real
// tolerance value, it just doesn't need the warning half of the line.
function SrConfidenceLine({ check }: { check: SrProximityCheck }) {
  const showWarning = check.confidence !== "proven" && check.confidence !== "n/a";
  const warningLabel = check.confidence === "extrapolated" ? "extrapolated — needs validation" : "new — needs validation";
  const toleranceLabel = check.tolerance_pct !== undefined ? `tolerance ±${check.tolerance_pct.toFixed(2)}%` : null;
  if (!showWarning && !toleranceLabel) return null;
  return (
    <p className="text-[9px]">
      {showWarning && <span style={{ color: "var(--down-text)" }}>⚠ {warningLabel}</span>}
      {showWarning && toleranceLabel && <span style={{ color: "var(--text-secondary)" }}> · </span>}
      {toleranceLabel && <span style={{ color: "var(--text-secondary)" }}>{toleranceLabel}</span>}
    </p>
  );
}

// Bar counts -> a human-relative label, per timeframe's own natural unit
// -- 15m switches from minutes to hours past the hour mark, the rest are
// a flat bars-to-unit multiple (1 bar = 1 of that timeframe's own unit).
function formatRecency(bars: number, timeframe: TrendTimeframe): string {
  if (timeframe === "15m") {
    const mins = bars * 15;
    return mins < 60 ? `${mins}m ago` : `${(mins / 60).toFixed(mins < 600 ? 1 : 0)}h ago`;
  }
  const unit = { "1h": "h", "1d": "d", "1w": "w", "1m": "mo" }[timeframe] ?? "";
  return `${bars}${unit} ago`;
}

function touchStatLabel(stats: SrTouchStats | null, timeframe: TrendTimeframe): string | null {
  if (!stats || stats.touch_count === 0) return null;
  const heldPct = Math.round((stats.rejection_count / stats.touch_count) * 100);
  const recency = stats.recency_bars !== null ? `, ${formatRecency(stats.recency_bars, timeframe)}` : "";
  return `${stats.touch_count} touch${stats.touch_count === 1 ? "" : "es"}, ${heldPct}% held${recency}`;
}

// Order Blocks (2026-08-24, approved mockup) -- the header's status
// badge is REPLACED with a count pill ("N bullish · M bearish") via
// CheckRow's existing statusText override, rather than showing the raw
// healthy/neutral word -- the count is more informative here than a
// pass/fail label, and this reuses the same override mechanism Market
// Structure/Price Location already use, no new CheckRow prop needed.
// Left undefined on "insufficient" so CheckRow falls back to its
// default statusLabel -- a fabricated "0 bullish · 0 bearish" would
// misrepresent a genuine data gap as a confirmed empty result.
function orderBlocksStatusText(check: OrderBlocksCheck): string | undefined {
  if (check.status === "insufficient") return undefined;
  const bullish = check.bullish_obs?.length ?? 0;
  const bearish = check.bearish_obs?.length ?? 0;
  return `${bullish} bullish · ${bearish} bearish`;
}

// Imbalance mention only appears when filled -- an unfilled imbalance
// gets no mention at all here (not a separate "open" label), same as a
// null imbalance getting no mention -- neither is requested by the
// approved mockup, and inventing one isn't this round's job.
function OrderBlockRow({ ob, direction, timeframe }: { ob: OrderBlock; direction: "bullish" | "bearish"; timeframe: TrendTimeframe }) {
  const color = direction === "bullish" ? "var(--accent-up-text)" : "var(--down-text)";
  const marker = direction === "bullish" ? "▲" : "▼";
  const frags = [formatRecency(ob.recency_bars, timeframe)];
  if (ob.premium_discount) frags.push(ob.premium_discount === "premium" ? "Premium" : "Discount");
  if (ob.imbalance?.filled) frags.push("Imbalance filled");
  return (
    <div className="flex items-baseline justify-between gap-2 text-[11px]">
      <span style={{ color }}>
        {marker} {ob.low.toFixed(2)}–{ob.high.toFixed(2)}
      </span>
      <span style={{ color: "var(--text-secondary)" }}>{frags.join(" · ")}</span>
    </div>
  );
}

// Bullish rows first, then bearish -- same top-3-per-direction lists
// trend_analyzer.py already selected (recency-only, see its own section
// header), no re-ranking here. Omits the whole list (not empty rows)
// when both sides are empty -- the header's own "0 bullish · 0 bearish"
// already says so.
function OrderBlocksList({ check, timeframe }: { check: OrderBlocksCheck; timeframe: TrendTimeframe }) {
  const bullish = check.bullish_obs ?? [];
  const bearish = check.bearish_obs ?? [];
  if (bullish.length === 0 && bearish.length === 0) return null;
  return (
    <div className="mt-1 flex flex-col gap-0.5">
      {bullish.map((ob, i) => (
        <OrderBlockRow key={`bull-${i}`} ob={ob} direction="bullish" timeframe={timeframe} />
      ))}
      {bearish.map((ob, i) => (
        <OrderBlockRow key={`bear-${i}`} ob={ob} direction="bearish" timeframe={timeframe} />
      ))}
    </div>
  );
}

// Premium/Discount (2026-08-24, approved mockup) -- deliberately NOT
// up/down: "premium"/"discount" is where price sits in the active
// range, not a favorability judgment (bullish structure in premium
// isn't "good" the way a healthy check is) -- using green/red here
// would read as a buy/sell signal that isn't actually being made. Both
// values share the same neutral grey tone; the badge TEXT itself
// (already "premium"/"discount", not a generic label) is what
// distinguishes them, so no information is lost by not color-coding.
// insufficient still gets the standard dim treatment.
function premiumDiscountTone(status: PremiumDiscountStatus): BadgeTone {
  if (status === "insufficient") return "dim";
  return "neutral";
}

// Liquidity Sweeps (2026-08-24, approved mockup) -- header keeps
// CheckRow's default healthy/neutral/insufficient badge unchanged (no
// tone/statusText override, unlike Market Structure/Price Location) --
// this check already uses the generic vocabulary by its own backend
// design, nothing to translate. The two lines below are fixed (always
// exactly one high-side, one low-side), not a variable-length list like
// Order Blocks -- so a null side gets an explicit "No {side}-side sweep
// active" line rather than being omitted, since there's no header count
// here to already convey that absence.
function LiquiditySweepLine({
  event,
  side,
  timeframe,
}: {
  event: LiquiditySweepEvent | null | undefined;
  side: "high" | "low";
  timeframe: TrendTimeframe;
}) {
  if (!event) {
    return (
      <p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
        No {side}-side sweep active
      </p>
    );
  }
  // A high-side sweep is by construction bearish (price wicked above a
  // swing high and reversed down); a low-side sweep is by construction
  // bullish -- direction comes from WHICH field this is, not a value on
  // the event itself (trend_analyzer.py never exposes a separate
  // direction field for this reason).
  const bullish = side === "low";
  const color = bullish ? "var(--accent-up-text)" : "var(--down-text)";
  const marker = bullish ? "▲" : "▼";
  const frags = [formatRecency(event.recency_bars, timeframe)];
  if (event.is_equal_pool) frags.push("equal pool");
  if (event.premium_discount) frags.push(event.premium_discount === "premium" ? "Premium" : "Discount");
  return (
    <div className="flex items-baseline justify-between gap-2 text-[11px]">
      <span style={{ color }}>
        {marker} {event.ref_price.toFixed(2)}
      </span>
      <span style={{ color: "var(--text-secondary)" }}>{frags.join(" · ")}</span>
    </div>
  );
}

function LiquiditySweepsLines({ check, timeframe }: { check: LiquiditySweepsCheck; timeframe: TrendTimeframe }) {
  if (check.status === "insufficient") return null;
  return (
    <div className="mt-1 flex flex-col gap-0.5">
      <LiquiditySweepLine event={check.latest_sweep_high} side="high" timeframe={timeframe} />
      <LiquiditySweepLine event={check.latest_sweep_low} side="low" timeframe={timeframe} />
    </div>
  );
}

// "Buy near support, Sell near resistance" -- straight from the same
// clustered zones the proximity check above already computed, just
// partitioned by which side of spot they sit on (trend_analyzer.py's
// nearest_support/nearest_resistance). Silent (no fabricated level) on
// whichever side has nothing within the timeframe's own cap -- same
// honest-degradation convention as the rest of this table. Touch/
// rejection/recency (approved mockup, 2026-08-23) folded into the same
// line as a parenthetical per side, rather than a separate line -- stays
// consistent with how this line already shows both sides at once, adds
// no extra vertical space. Silent (no parenthetical at all) when a side
// has never been swing-touched in the fetched history -- same
// honest-degradation convention, not "0 touches" clutter.
function BuySellLevels({ check, timeframe }: { check: SrProximityCheck; timeframe: TrendTimeframe }) {
  // == null (not === null) catches BOTH null (a real "no zone on this
  // side" result) AND undefined (the insufficient-data branch omits
  // these fields entirely -- live bug found: DCAL's 15m/1h were
  // Upstox-not_connected while other timeframes had real data, and the
  // old === null check let undefined slip through to .toFixed() below).
  const hasSupport = check.nearest_support != null;
  const hasResistance = check.nearest_resistance != null;
  if (!hasSupport && !hasResistance) return null;
  const supportStat = touchStatLabel(check.nearest_support_stats ?? null, timeframe);
  const resistanceStat = touchStatLabel(check.nearest_resistance_stats ?? null, timeframe);
  return (
    <p className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
      {hasSupport && (
        <span>
          Buy near <span style={{ color: "var(--accent-up-text)" }}>{check.nearest_support!.toFixed(2)}</span>
          {supportStat && <span> ({supportStat})</span>}
        </span>
      )}
      {hasSupport && hasResistance && "  ·  "}
      {hasResistance && (
        <span>
          Sell near <span style={{ color: "var(--down-text)" }}>{check.nearest_resistance!.toFixed(2)}</span>
          {resistanceStat && <span> ({resistanceStat})</span>}
        </span>
      )}
    </p>
  );
}

// Reaction Classification (2026-08-24, approved mockup, nested inside
// the S/R proximity row -- last of the 6 Phase 2 primitives to get UI).
// Deliberately scoped to nearest_support/nearest_resistance ONLY (the
// same two zones BuySellLevels above already refers to), NOT the top-3-
// per-side support_levels/resistance_levels lists -- keeps the card
// from growing past what one zone-pair's worth of history needs.
//
// Cap: top 3 most recent reactions per zone -- reuses the same "3" this
// app already settled on for Order Blocks' own top-3-per-direction
// selection, rather than picking a fresh number. reactions[] arrives in
// chronological (oldest-first) order from the backend, so it's re-
// sorted by bar_recency ascending here before slicing -- NOT already
// most-recent-first.
const REACTION_DISPLAY_CAP = 3;

const REACTION_CATEGORY_LABEL: Record<ReactionCategory, string> = {
  STRONG_REJECTION: "Strong rejection",
  WEAK_REJECTION: "Weak rejection",
  NO_REACTION: "No reaction",
  BREAKOUT: "Breakout",
  BREAKDOWN: "Breakdown",
  FAILED_BREAKOUT: "Failed breakout",
  FAILED_BREAKDOWN: "Failed breakdown",
};

// Per the approved mockup: rejections (strong/weak) are favorable for
// the level holding, so "up"; NO_REACTION is genuinely uninformative,
// so neutral grey; the whole breakout/breakdown/failed_* family is
// "down" regardless of whether the break itself succeeded or failed --
// all four represent the level being tested hard or failing outright,
// worth flagging the same way rather than distinguishing degrees here.
function reactionTone(category: ReactionCategory): BadgeTone {
  if (category === "STRONG_REJECTION" || category === "WEAK_REJECTION") return "up";
  if (category === "NO_REACTION") return "neutral";
  return "down";
}

// Omits entirely (not an empty header) when the zone has no classified
// reactions yet, or when there's no zone on this side at all (price ==
// null) -- same honest-degradation convention as BuySellLevels above,
// which already silently omits a side with nothing to show.
function ReactionSubBox({ price, stats, timeframe }: { price: number | null | undefined; stats: SrTouchStats | null | undefined; timeframe: TrendTimeframe }) {
  if (price == null || !stats || stats.reactions.length === 0) return null;
  const recent = [...stats.reactions].sort((a, b) => a.bar_recency - b.bar_recency).slice(0, REACTION_DISPLAY_CAP);
  return (
    <div className="mt-1 rounded px-2 py-1" style={{ backgroundColor: "color-mix(in srgb, var(--text-secondary) 6%, transparent)" }}>
      <p className="text-[9px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
        Recent reactions at {price.toFixed(2)}
      </p>
      <div className="mt-0.5 flex flex-col gap-0.5">
        {recent.map((r, i) => (
          <div key={i} className="flex items-baseline justify-between gap-2 text-[10px]">
            <span style={{ color: TONE_ACCENT_COLOR[reactionTone(r.category)] }}>{REACTION_CATEGORY_LABEL[r.category]}</span>
            <span style={{ color: "var(--text-secondary)" }}>{formatRecency(r.bar_recency, timeframe)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// Timeframe Summary (approved mockup, 2026-08-24) -- own tone mapping,
// distinct from both statusTone's healthy/neutral scale and Market
// Structure's bullish/bearish/transitional one: the 4 "_WATCH" tags all
// share "warning" (in-progress, not yet a confirmed setup -- same
// amber Market Structure's "transitional" already uses), LONG_SETUP/
// SHORT_SETUP get up/down (a genuine actionable read), WAIT is neutral
// grey (no read yet), NO_TRADE/insufficient are dim (sit out / no data).
// Exported (2026-08-26) -- TopDownSummaryBanner reuses this EXACT
// mapping for its own STATUS badge, per explicit instruction ("reusing
// TimeframeSummaryBox's exact tone mapping"), not a re-derived copy.
export const SIGNAL_TONE: Record<TimeframeSignalType, BadgeTone> = {
  LONG_SETUP: "up",
  SHORT_SETUP: "down",
  WAIT: "neutral",
  NO_TRADE: "dim",
  BREAKOUT_WATCH: "warning",
  BREAKDOWN_WATCH: "warning",
  PULLBACK_WATCH: "warning",
  REVERSAL_WATCH: "warning",
  insufficient: "dim",
};

export const TONE_ACCENT_COLOR: Record<BadgeTone, string> = {
  up: "var(--accent-up)",
  down: "var(--down)",
  neutral: "var(--text-secondary)",
  dim: "var(--text-secondary)",
  warning: "var(--warning-text)",
};

export function signalLabel(status: TimeframeSignalType): string {
  return status === "insufficient" ? "No data" : status.replace(/_/g, " ");
}

// Visually distinct from the CheckRow list above it (border-left accent
// + muted fill, not another bordered-top row) -- this is a synthesis of
// everything above it, not one more check in the same list. The scope
// disclaimer is REQUIRED per spec, always rendered regardless of status,
// so this never reads as a cross-timeframe recommendation (that's
// Phase 3, not built yet).
function TimeframeSummaryBox({ summary, timeframe }: { summary: TimeframeSummaryCheck; timeframe: TrendTimeframe }) {
  const tone = SIGNAL_TONE[summary.status];
  return (
    <div
      className="mt-3 rounded-md px-3 py-2"
      style={{
        borderLeft: `3px solid ${TONE_ACCENT_COLOR[tone]}`,
        backgroundColor: "color-mix(in srgb, var(--text-secondary) 8%, transparent)",
      }}
    >
      <p className="text-[9px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-secondary)" }}>
        {TIMEFRAME_LABELS[timeframe]} only — not cross-timeframe
      </p>
      <div className="mt-1">
        <Badge tone={tone}>{signalLabel(summary.status)}</Badge>
      </div>
      <p className="mt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>
        {summary.detail}
      </p>
    </div>
  );
}

export function TrendAnalyzerGrid({ data }: { data: TrendAnalysisResponse }) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
      {TIMEFRAME_ORDER.map((tf) => {
        const result = data.timeframes[tf];
        return (
          <GlassCard key={tf}>
            <div className="mb-1 flex items-center justify-between gap-2">
              <h3 className="font-[family-name:var(--font-heading)] text-base font-semibold" style={{ color: "var(--text-primary)" }}>
                {TIMEFRAME_LABELS[tf]}
              </h3>
              <Badge tone={verdictTone(result.overall)}>{verdictLabel(result.overall)}</Badge>
            </div>
            <div>
              <CheckRow
                label="Market Structure"
                check={result.market_structure}
                tone={marketStructureTone(result.market_structure.status)}
                statusText={result.market_structure.status}
              />
              <CheckRow
                label="Price Location"
                check={result.price_location}
                tone={priceLocationTone(result.price_location.status)}
                statusText={result.price_location.status}
                extra={<PriceLocationChips check={result.price_location} />}
              />
              <CheckRow
                label="Premium/Discount"
                check={result.premium_discount}
                tone={premiumDiscountTone(result.premium_discount.status)}
                statusText={result.premium_discount.status}
              />
              <CheckRow label="Liquidity Sweeps" check={result.liquidity_sweeps} extra={<LiquiditySweepsLines check={result.liquidity_sweeps} timeframe={tf} />} />
              <CheckRow
                label="Order Blocks"
                check={result.order_blocks}
                statusText={orderBlocksStatusText(result.order_blocks)}
                extra={<OrderBlocksList check={result.order_blocks} timeframe={tf} />}
              />
              {CHECK_LABELS.map(({ key, label }) => (
                <CheckRow
                  key={key}
                  label={label}
                  check={result[key]}
                  extra={
                    key === "sr_proximity" ? (
                      <>
                        <BuySellLevels check={result.sr_proximity} timeframe={tf} />
                        <ReactionSubBox price={result.sr_proximity.nearest_support} stats={result.sr_proximity.nearest_support_stats} timeframe={tf} />
                        <ReactionSubBox price={result.sr_proximity.nearest_resistance} stats={result.sr_proximity.nearest_resistance_stats} timeframe={tf} />
                      </>
                    ) : undefined
                  }
                  confidenceNode={key === "sr_proximity" ? <SrConfidenceLine check={result.sr_proximity} /> : undefined}
                />
              ))}
            </div>
            <TimeframeSummaryBox summary={result.timeframe_summary} timeframe={tf} />
          </GlassCard>
        );
      })}
    </div>
  );
}
