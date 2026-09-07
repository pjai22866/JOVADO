// not_applicable (index scope, 2026-08-22): Volume for an index -- not a
// data gap ("insufficient"), the check doesn't exist for this instrument
// type. Excluded from the timeframe's overall AND-logic on the backend;
// the frontend needs to render it distinctly too (see TrendAnalyzerGrid).
export type CheckStatus = "healthy" | "neutral" | "unhealthy" | "insufficient" | "not_applicable";
export type Confidence = "proven" | "extrapolated" | "new" | "n/a";
export type TimeframeVerdict = "ready" | "not_ready" | "insufficient_data";

export interface TrendCheck {
  status: CheckStatus;
  detail: string;
  confidence: Confidence;
  [key: string]: unknown; // per-check numeric fields (distance_pct, range_atr_ratio, relative_volume, ...)
}

// nearest_support/nearest_resistance are the same clustered zones as
// nearest_zone, just partitioned by which side of spot they sit on --
// added for the Buy/Sell-level UI (approved mockup, 2026-08-22).
// support_levels/resistance_levels are the top-3-per-side (by n_windows
// confluence strength) zones within the timeframe's cap -- added for the
// multi-line chart overlay (approved fix, 2026-08-22); nearest_support/
// nearest_resistance are unchanged and still drive the Buy/Sell-level UI.
// confluent (2026-08-22): true when this 15m/1h/1d level sits within a
// HIGHER timeframe's own cluster tolerance of that timeframe's single
// strongest zone -- drives the thicker-line chart treatment. Always
// false on 1w/1m (never a highlighted target, see trend_analyzer.py's
// _mark_confluence).
// touch_count/rejection_count/breakout_count/recency_bars (2026-08-22):
// an independent evidence layer from actual historical price reaction
// at this zone (swing-point touches + their outcome), not a restatement
// of n_windows (which only measures how many different LOOKBACK LENGTHS
// agree on the price). recency_bars is null only if the zone has never
// been touched by a swing point in the fetched history. Wired into the
// Buy/Sell-level line (2026-08-23) -- see TouchStats in TrendAnalyzerGrid.
//
// Reaction Classification (2026-08-23) -- reactions[] is a per-touch
// breakdown of the SAME touches already counted in touch_count/
// rejection_count/breakout_count above, additive alongside them (those
// three fields are unchanged, still the aggregate view). Each entry
// classifies one historical touch into one of 7 categories using two
// new measurements (wick_ratio, move_atr) -- see trend_analyzer.py's own
// section header for the full threshold provenance (both live-validated
// against real RELIANCE/DCAL touches, not assumed). NOT a standalone
// check -- descriptive detail about a zone sr_proximity already owns.
export type ReactionCategory =
  | "STRONG_REJECTION"
  | "WEAK_REJECTION"
  | "NO_REACTION"
  | "BREAKOUT"
  | "FAILED_BREAKOUT"
  | "BREAKDOWN"
  | "FAILED_BREAKDOWN";

export interface ReactionEvent {
  bar_recency: number;
  category: ReactionCategory;
  // (far-side wick) / (candle's own high-low range) -- upper wick for a
  // resistance touch, lower wick for a support touch. 0 if the touch
  // candle had no range.
  wick_ratio: number;
  // how far price moved away from (rejection) or beyond (breakout) the
  // zone within the same outcome window, in units of the zone's own
  // per-timeframe ATR period -- 0 if ATR wasn't available at that bar.
  move_atr: number;
}

export interface SrLevel {
  price: number;
  n_windows: number;
  confluent: boolean;
  touch_count: number;
  rejection_count: number;
  breakout_count: number;
  recency_bars: number | null;
  reactions: ReactionEvent[];
}

// Same shape as SrLevel's touch fields, without price/n_windows/confluent
// -- nearest_support/nearest_resistance are ranked by DISTANCE while
// support_levels/resistance_levels are ranked by STRENGTH, so the
// nearest-by-distance zone isn't guaranteed to be one of the top-3-by-
// strength zones above; the backend computes this pair separately
// rather than trying to find a match that might not exist (2026-08-23).
export interface SrTouchStats {
  touch_count: number;
  rejection_count: number;
  breakout_count: number;
  recency_bars: number | null;
  reactions: ReactionEvent[];
}

export interface SrProximityCheck extends TrendCheck {
  // ATR-adaptive (2026-08-22): a floor over the timeframe's proven flat
  // baseline, max(flat, ATR_MULT * atr_pct) -- see trend_analyzer.py's
  // _SR_ATR_MULT for the full provenance. Absent only on the
  // "insufficient" (no data at all) branch. Shown as a small footnote
  // next to the confidence flag (2026-08-23) -- an internal mechanism
  // parameter (how wide the zone-matching band is), not a market
  // observation, so it's kept out of the main detail/Buy-Sell lines.
  tolerance_pct?: number;
  nearest_zone: number | null;
  nearest_support: number | null;
  nearest_resistance: number | null;
  nearest_support_stats: SrTouchStats | null;
  nearest_resistance_stats: SrTouchStats | null;
  support_levels: SrLevel[];
  resistance_levels: SrLevel[];
}

// Market Structure (Phase 2, 2026-08-23) -- classical HH/HL/LH/LL
// sequencing + BOS/CHoCH, per-timeframe independent (Weekly bullish
// while Hourly bearish simultaneously is expected, not reconciled here
// -- that's a later top-down synthesis step). status uses its OWN
// vocabulary (bullish/bearish/transitional/insufficient), deliberately
// NOT the healthy/neutral/unhealthy MarketStructureStatus other checks
// use -- "healthy" has no bullish/bearish-specific meaning elsewhere in
// this app (RSI's healthy isn't bullish-specific, ADX's isn't either),
// so overloading it here would break that consistency. Backend excludes
// this check from the timeframe's overall AND-logic entirely for the
// same reason -- see trend_analyzer.py's _analyze_timeframe.
export type MarketStructureStatus = "bullish" | "bearish" | "transitional" | "insufficient";

export interface MarketStructureSwing {
  price: number;
  recency_bars: number;
}

export interface MarketStructureEvent {
  type: "bos" | "choch";
  side: "high" | "low";
  ref_price: number;
  recency_bars: number;
}

export interface MarketStructureCheck {
  status: MarketStructureStatus;
  detail: string;
  confidence: Confidence;
  // Optional, not just nullable -- both "insufficient" branches
  // (not enough bars for any swing, and not enough classified swings to
  // pick a structure yet) omit these entirely rather than setting null.
  latest_swing_high?: MarketStructureSwing | null;
  latest_swing_low?: MarketStructureSwing | null;
  latest_event?: MarketStructureEvent | null;
}

// Order Blocks + Imbalance (Phase 2 continuation, 2026-08-23). Source:
// Jaimin's own trading notes, not general SMC/ICT consensus. "Imbalance"
// is his term for the standard 3-candle gap -- never "FVG" anywhere in
// this codebase, by instruction. status reuses the ordinary
// healthy/neutral/insufficient vocabulary (unlike Market Structure) --
// "healthy" here genuinely means "a real OB zone was found", a
// legitimate favorability-style binary. Still excluded from the
// timeframe's overall AND-logic though (see trend_analyzer.py) so this
// new, unvalidated check doesn't silently make "ready" harder to reach
// for every existing symbol.
export interface OrderBlockImbalance {
  zone_low: number;
  zone_high: number;
  // NON_REPAINTING, monotonic -- once filled, stays filled. filled_recency_bars
  // is null only while filled is false.
  filled: boolean;
  filled_recency_bars: number | null;
}

export interface OrderBlockSourceEvent {
  type: "bos" | "choch";
  ref_price: number;
  recency_bars: number;
}

// high/low/midpoint are ALL stored -- Jaimin's notes say the zone
// reference is "either the base or the 50% mark", deliberately not
// picked yet; that decision waits for actual entry-logic work.
// imbalance is null on the ~60% of OBs with no window=0 confluence --
// see trend_analyzer.py's Order Blocks section for why window=0
// specifically (looser windows made confluence trivially common).
// premium_discount (2026-08-23): which half of the CURRENT active range
// this OB's own midpoint sits in -- null only if the range itself isn't
// available (no confirmed swing on one side yet, rare in practice).
export interface OrderBlock {
  high: number;
  low: number;
  midpoint: number;
  premium_discount: "premium" | "discount" | null;
  recency_bars: number;
  source_event: OrderBlockSourceEvent;
  imbalance: OrderBlockImbalance | null;
}

export interface OrderBlocksCheck {
  status: CheckStatus;
  detail: string;
  confidence: Confidence;
  // Optional -- the "no data at all for this timeframe" branch (Upstox
  // not_connected etc.) reuses the generic insufficient dict, which
  // omits these entirely rather than setting empty arrays.
  bullish_obs?: OrderBlock[];
  bearish_obs?: OrderBlock[];
}

// Premium/Discount (Phase 2 continuation, 2026-08-23) -- where current
// price sits within the active structural range (Market Structure's own
// latest_swing_high/latest_swing_low, no new range concept). status
// uses its own binary vocabulary (premium/discount), same reasoning as
// Market Structure -- not the healthy/neutral CheckStatus vocabulary.
// No "Equilibrium" third state (a small band around the exact 50% line
// some ICT sources use) -- deliberately skipped, real float prices
// essentially never land exactly on the midpoint; can be added later as
// a small backward-compatible change if it turns out to matter.
// Excluded from the timeframe's overall AND-logic, same reasoning as
// Market Structure/Order Blocks (directional/contextual, not pass/fail).
export type PremiumDiscountStatus = "premium" | "discount" | "insufficient";

export interface PremiumDiscountCheck {
  status: PremiumDiscountStatus;
  detail: string;
  confidence: Confidence;
  // Optional -- omitted entirely on the "insufficient" branches (no data
  // at all, or range not yet established), not just set to zero/null.
  range_low?: number;
  range_high?: number;
  midpoint?: number;
  distance_from_midpoint_pct?: number;
}

// Liquidity Sweeps / Equal Highs-Lows (Phase 2 continuation, 2026-08-23)
// -- a wick-only breach beyond a swing high/low (or an "equal" pool of
// two nearby swings) that reverses WITHOUT a close beyond the level --
// distinct from Market Structure's BOS/CHoCH, which requires a close
// beyond. status reuses the ordinary healthy/neutral/insufficient
// vocabulary (like Order Blocks) -- "healthy" means "a confirmed sweep
// exists", not a favorability judgment; bias comes from each event's
// own `direction` field. Excluded from the timeframe's overall
// AND-logic, same reasoning as Market Structure/Order Blocks/
// Premium-Discount.
//
// confidence DOES get downgraded to "extrapolated" for index scope
// (unlike the other three Phase 2 checks, which stay "new" always) --
// its equal-pool tolerance reuses the S/R engine's own ATR-calibrated
// tolerance, a genuinely stock-tuned number, so it inherits that
// provenance indirectly. See trend_analyzer.py's own section header for
// the full reasoning.
export interface LiquiditySweepEvent {
  ref_price: number;
  recency_bars: number;
  // true when the swept level was an "equal highs/lows" pool (two
  // nearby swings, not just one) -- informational, not a detection gate.
  is_equal_pool: boolean;
  // null only if the active structural range itself isn't available yet
  // (same rarity as OrderBlock's own premium_discount null case).
  premium_discount: "premium" | "discount" | null;
}

export interface LiquiditySweepsCheck {
  status: CheckStatus;
  detail: string;
  confidence: Confidence;
  // One active reference per side at any time (mirrors Market
  // Structure's own latest_swing_high/latest_swing_low shape, not
  // Order Blocks' top-3 list) -- null when that side has no confirmed
  // sweep in the fetched history. Omitted entirely (not just null) only
  // on the "no data at all" insufficient branch.
  latest_sweep_high?: LiquiditySweepEvent | null;
  latest_sweep_low?: LiquiditySweepEvent | null;
}

// Price Location (Phase 2 capstone, 2026-08-24) -- a rollup of current
// spot's position using S/R proximity, Market Structure's latest BOS/
// CHoCH, Order Blocks, Premium/Discount, and Liquidity Sweeps, all
// already computed -- pure synthesis, no new detection. status is its
// own vocabulary (same precedent as MarketStructureStatus/
// PremiumDiscountStatus, not the generic CheckStatus), one of 8
// categories picked by precedence (BREAKOUT/BREAKDOWN -> RETEST ->
// AT_/NEAR_/MID_RANGE -- see trend_analyzer.py's own section header for
// the exact rules and the RETEST staleness-cap provenance). Excluded
// from the timeframe's overall AND-logic, same reasoning as every other
// Phase 2 check.
//
// The three extra fields are informational annotations that do NOT
// affect `status` -- a single authoritative source drives the category,
// these are supporting context read alongside it.
//
// confidence downgrades to "extrapolated" for index scope (unlike
// Market Structure/Order Blocks/Premium-Discount) -- same reasoning as
// Liquidity Sweeps: its AT_/NEAR_ boundaries reuse tolerance_pct/
// ideal_max, both _SR_ATR_MULT-derived (a stock-tuned number).
export type PriceLocationStatus =
  | "AT_SUPPORT"
  | "NEAR_SUPPORT"
  | "MID_RANGE"
  | "NEAR_RESISTANCE"
  | "AT_RESISTANCE"
  | "BREAKOUT"
  | "BREAKDOWN"
  | "RETEST"
  | "insufficient";

export interface PriceLocationCheck {
  status: PriceLocationStatus;
  detail: string;
  confidence: Confidence;
  // Omitted entirely (not just null) only on the "insufficient" branch.
  premium_discount?: "premium" | "discount" | null;
  inside_order_block?: "bullish" | "bearish" | null;
  recent_sweep?: "bullish" | "bearish" | null;
}

// Timeframe Summary (Phase 2/UI capstone, 2026-08-24) -- a deterministic
// verdict TAG (spec Section 23's 8 Signal Types) plus a one-line plain-
// language reason, generated purely from checks already computed for
// this timeframe (Market Structure, Price Location, Reaction
// Classification, and -- via Price Location's own rollup fields --
// Order Blocks/Premium-Discount/Liquidity Sweeps as supporting context
// only). NOT a new signal or score. Excluded from the timeframe's
// overall AND-logic, same reasoning as every other Phase 2 check.
//
// confidence downgrades to "extrapolated" for index scope, same
// reasoning as Price Location (several branches key directly off
// price_location.status, itself downgraded via _SR_ATR_MULT).
//
// The "1D only -- not cross-timeframe" scope disclaimer is NOT part of
// this shape -- the frontend renders it itself from TIMEFRAME_LABELS,
// no backend field needed for a static per-timeframe string.
export type TimeframeSignalType =
  | "WAIT"
  | "LONG_SETUP"
  | "SHORT_SETUP"
  | "NO_TRADE"
  | "BREAKOUT_WATCH"
  | "BREAKDOWN_WATCH"
  | "PULLBACK_WATCH"
  | "REVERSAL_WATCH"
  | "insufficient";

export interface TimeframeSummaryCheck {
  status: TimeframeSignalType;
  detail: string;
  confidence: Confidence;
}

export interface TrendTimeframeResult {
  overall: TimeframeVerdict;
  sr_proximity: SrProximityCheck;
  consolidation: TrendCheck;
  volume: TrendCheck;
  adx: TrendCheck;
  rsi_room: TrendCheck;
  velocity: TrendCheck;
  market_structure: MarketStructureCheck;
  order_blocks: OrderBlocksCheck;
  premium_discount: PremiumDiscountCheck;
  liquidity_sweeps: LiquiditySweepsCheck;
  price_location: PriceLocationCheck;
  timeframe_summary: TimeframeSummaryCheck;
}

export type TrendTimeframe = "15m" | "1h" | "1d" | "1w" | "1m";

// Phase 3 -- Top-Down Cross-Timeframe Synthesis (2026-08-26). Symbol-
// level, not per-timeframe -- pure post-processing over the 5
// timeframes already above, no new detection. `status` reuses the exact
// same TimeframeSignalType vocabulary as TimeframeSummaryCheck (no 9th
// tag needed -- see trend_analyzer.py's own section header for why the
// reclassification logic makes that true).
//
// htf_bias.status has its OWN 5-value vocabulary (bullish/bearish/
// transitional/mixed/insufficient) -- "mixed" is new here: a genuine
// Monthly-vs-Weekly conflict that Daily didn't resolve, distinct from
// "transitional" (nobody has an opinion). basis is a compact "(source)"
// label for the banner (e.g. "Monthly", "M bearish · W bullish") --
// kept as its own structured field rather than the frontend regex-
// parsing detail's full prose for the same information. null only when
// there's no HTF opinion at all to attribute (the insufficient branch).
export interface HtfBias {
  status: "bullish" | "bearish" | "transitional" | "mixed" | "insufficient";
  detail: string;
  basis: string | null;
}

// current_phase/key_location/entry_trigger are deliberately loose
// (plain descriptive phrases / reused per-timeframe enum values, not
// tight enums of their own) -- approved mockup renders them as plain
// muted text, no badge coloring, so no tone-mapping exhaustiveness is
// needed here the way HtfBias's 5-value status needs one.
export interface CurrentPhaseInfo {
  status: string;
  detail: string;
}

// key_location is a lightweight copy of 1D's own price_location (status
// + detail only) -- reused directly, not recomputed. null fields only
// when Daily itself has no location yet.
export interface KeyLocationInfo {
  status: string | null;
  detail: string | null;
}

// entry_trigger.timeframe is null exactly when raw_tag is "insufficient"
// (no 1H or 15m data at all) -- the two always travel together.
export interface EntryTriggerInfo {
  timeframe: "1h" | "15m" | null;
  raw_tag: string;
  detail: string;
}

export interface TopDownSummary {
  status: TimeframeSignalType;
  detail: string;
  confidence: Confidence;
  htf_bias: HtfBias;
  current_phase: CurrentPhaseInfo;
  key_location: KeyLocationInfo;
  entry_trigger: EntryTriggerInfo;
}

// No composite/overall-across-timeframes field anywhere in the per-
// timeframe shape above -- 5 independent timeframe verdicts, each
// itself an explicit AND of 6 independent checks
// (backend/app/engines/research/trend_analyzer.py). top_down_summary is
// the one deliberate exception -- a genuine symbol-level synthesis,
// explicitly NOT a score (see its own field-level comments above).
export interface TrendAnalysisResponse {
  symbol: string;
  timeframes: Record<TrendTimeframe, TrendTimeframeResult>;
  top_down_summary: TopDownSummary;
}
