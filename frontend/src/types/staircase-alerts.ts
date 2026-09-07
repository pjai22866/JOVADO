export type StaircaseTriggerType = "staircase" | "vote" | "both";

export interface StaircaseAlertRow {
  symbol: string;
  trigger_type: StaircaseTriggerType;
  staircase_active: boolean;
  staircase_days: number;
  vote_headline: string;
  vote_sentence: string;
  obv_divergence: "NONE" | "BULLISH" | "BEARISH";
  breakout_verdict: string | null;
}

export interface StaircaseAlertsResponse {
  as_of_date: string | null;
  available_dates: string[];
  alerts: StaircaseAlertRow[];
}
