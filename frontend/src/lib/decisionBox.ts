import type { Verdict } from "@/types/stock-profile";

// Ported from the Streamlit project's tabs/stock_profile.py lines
// 2076-2162 (Decision Box). BUY-signal plans enter near daily support and
// target daily resistance; SELL-signal plans do the mirror image; a
// neutral/hold signal leans toward whichever level price sits closer to.
// The stop is always 1% beyond the entry level, never derived from ATR —
// this box is about "where the level is", not a full risk model (that's
// the separate risk engine/backtest concern, out of scope here).

export type Direction = "LONG" | "SHORT";

export interface AgainstTrendPlan {
  direction: Direction;
  near: "support" | "resistance";
  entry: number;
  stop: number;
  target: number;
  rr: number;
}

export interface DecisionBoxResult {
  direction: Direction | null;
  headline: string;
  entry: number | null;
  stop: number | null;
  target: number | null;
  rr: number | null;
  isAgainstBias: boolean;
  against: AgainstTrendPlan | null;
  why: string;
}

const FLAG_EMOJI = /[\u{1F534}⚠\u{1F507}✅⚡\u{1F4CA}\u{1F4CD}]\s*/gu;

function cleanFlag(flag: string): string {
  return flag.replace(FLAG_EMOJI, "");
}

function round(value: number, decimals: number): number {
  const mult = 10 ** decimals;
  return Math.round(value * mult) / mult;
}

export function computeDecisionBox(verdict: Verdict, price: number): DecisionBoxResult {
  const daily = verdict.action_levels?.daily;
  const dSup = daily?.sup ?? null;
  const dRes = daily?.res ?? null;
  const bullish = verdict.signal === "BUY" || verdict.signal === "STRONG_BUY";
  const bearish = verdict.signal === "SELL" || verdict.signal === "STRONG_SELL";

  let direction: Direction | null = null;
  let entry = 0;
  let stop = 0;
  let target = 0;

  if (bullish && dSup && dRes) {
    direction = "LONG";
    entry = dSup;
    stop = round(dSup * 0.99, 2);
    target = dRes;
  } else if (bearish && dSup && dRes) {
    direction = "SHORT";
    entry = dRes;
    stop = round(dRes * 1.01, 2);
    target = dSup;
  } else if (dSup && dRes) {
    const mid = (dSup + dRes) / 2;
    if ((price || dSup) <= mid) {
      direction = "LONG";
      entry = dSup;
      stop = round(dSup * 0.99, 2);
      target = dRes;
    } else {
      direction = "SHORT";
      entry = dRes;
      stop = round(dRes * 1.01, 2);
      target = dSup;
    }
  }

  let rr: number | null = null;
  if (entry && stop && target) {
    const risk = Math.abs(entry - stop);
    const reward = Math.abs(target - entry);
    rr = risk ? round(reward / risk, 1) : 0;
  }

  const biasWord = bullish ? "BULLISH" : bearish ? "BEARISH" : "NEUTRAL";
  const isAgainstBias =
    (direction === "LONG" && biasWord === "BEARISH") || (direction === "SHORT" && biasWord === "BULLISH");

  let headline: string;
  if (entry && direction) {
    const near = direction === "LONG" ? "support" : "resistance";
    headline = `${direction} — near ${near} ₹${entry.toFixed(2)}`;
    if (isAgainstBias) headline += ` · against ${biasWord} bias`;
  } else {
    headline = "No clear levels — wait";
  }

  let against: AgainstTrendPlan | null = null;
  if (dSup && dRes) {
    if (direction === "SHORT") {
      const atEntry = dSup;
      const atStop = round(dSup * 0.99, 2);
      const atTarget = dRes;
      const atRisk = Math.abs(atEntry - atStop);
      const atReward = Math.abs(atTarget - atEntry);
      against = {
        direction: "LONG",
        near: "support",
        entry: atEntry,
        stop: atStop,
        target: atTarget,
        rr: atRisk ? round(atReward / atRisk, 1) : 0,
      };
    } else {
      const atEntry = dRes;
      const atStop = round(dRes * 1.01, 2);
      const atTarget = dSup;
      const atRisk = Math.abs(atEntry - atStop);
      const atReward = Math.abs(atTarget - atEntry);
      against = {
        direction: "SHORT",
        near: "resistance",
        entry: atEntry,
        stop: atStop,
        target: atTarget,
        rr: atRisk ? round(atReward / atRisk, 1) : 0,
      };
    }
  }

  const whySource = (bearish || (verdict.confidence ?? 0) < 50 ? verdict.red_flags : verdict.green_flags) ?? [];
  const why = whySource.slice(0, 2).map(cleanFlag).join(" · ");

  return {
    direction,
    headline,
    entry: entry || null,
    stop: stop || null,
    target: target || null,
    rr,
    isAgainstBias,
    against,
    why,
  };
}
