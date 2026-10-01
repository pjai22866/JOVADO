import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type {
  CanonicalContextGate,
  ContextGateDisposition,
  ContextState,
  MultiTimeframeContextReport,
  ResearchTimeframe,
} from "@/types/research-v2";

const TIMEFRAME_LABEL: Record<ResearchTimeframe, string> = {
  M: "1M",
  W: "1W",
  D: "1D",
  "1H": "1H",
  "15m": "15m",
};

const GATE_LABEL: Record<CanonicalContextGate["name"], string> = {
  DIRECTION: "Direction",
  STRUCTURE: "Structure",
  LOCATION: "Location",
  MOMENTUM: "Momentum",
  TRIGGER: "Trigger",
  PARTICIPATION: "Participation",
  MARKET_CONTEXT: "Market",
  SEASONALITY: "Seasonality",
  RISK: "Risk",
};

function humanize(value: string): string {
  return value.toLowerCase().replaceAll("_", " ").replace(/(^|\s)\S/g, (letter) => letter.toUpperCase());
}

function stateTone(state: ContextState): BadgeTone {
  if (state === "FAVOURABLE") return "up";
  if (state === "AVOID") return "down";
  if (state === "WAIT_FOR_CONFIRMATION") return "warning";
  return "dim";
}

function gateTone(disposition: ContextGateDisposition): BadgeTone {
  if (disposition === "PASS") return "up";
  if (disposition === "BLOCK") return "down";
  if (disposition === "WAIT") return "warning";
  return "dim";
}

function gateColor(disposition: ContextGateDisposition): string {
  if (disposition === "PASS") return "var(--accent-up)";
  if (disposition === "BLOCK") return "var(--down)";
  if (disposition === "WAIT") return "var(--warning-text)";
  return "var(--text-secondary)";
}

function compactDate(value: string | null): string {
  if (!value) return "No confirmed close";
  return new Intl.DateTimeFormat("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    timeZone: "Asia/Kolkata",
  }).format(new Date(value));
}

export function MultiTimeframeContextMatrix({ context }: { context: MultiTimeframeContextReport }) {
  return (
    <section aria-labelledby="context-matrix-title">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em]" style={{ color: "var(--accent-up-text)" }}>
            Confirmed evidence rail
          </p>
          <h2 id="context-matrix-title" className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Multi-timeframe decision context
          </h2>
          <p className="mt-1 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            No weighted score: one blocking gate cannot be cancelled by several indicators. This is research context, not an entry instruction.
          </p>
        </div>
        <Badge tone={context.status === "COMPLETE" ? "up" : context.status === "PARTIAL" ? "warning" : "dim"}>
          {humanize(context.status)}
        </Badge>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {context.timeframes.map((item) => {
          const primaryMessage = item.blockers[0] ?? item.pending_confirmations[0] ?? item.headline;
          return (
            <GlassCard key={item.timeframe} className="flex min-h-[250px] flex-col p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
                    {TIMEFRAME_LABEL[item.timeframe]}
                  </p>
                  <p className="mt-0.5 text-[10px] tabular-nums" style={{ color: "var(--text-secondary)" }}>
                    {compactDate(item.confirmed_through)}
                  </p>
                </div>
                <Badge tone={stateTone(item.state)}>{humanize(item.state)}</Badge>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2">
                <span className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>Bias</span>
                <Badge tone={item.bias === "BULLISH" ? "up" : item.bias === "BEARISH" ? "down" : "neutral"}>
                  {humanize(item.bias)}
                </Badge>
              </div>

              <div className="mt-3 grid grid-cols-9 gap-1" aria-label={`${TIMEFRAME_LABEL[item.timeframe]} evidence gates`}>
                {item.gates.map((gate) => (
                  <span
                    key={gate.name}
                    className="h-2 rounded-full"
                    style={{ backgroundColor: gateColor(gate.disposition), opacity: gate.disposition === "UNAVAILABLE" ? 0.35 : 0.9 }}
                    title={`${GATE_LABEL[gate.name]}: ${humanize(gate.disposition)} — ${gate.headline}`}
                  />
                ))}
              </div>

              <p className="mt-4 flex-1 text-xs leading-5" style={{ color: item.state === "AVOID" ? "var(--down-text)" : item.state === "FAVOURABLE" ? "var(--accent-up-text)" : "var(--text-primary)" }}>
                {primaryMessage}
              </p>

              <details className="mt-4 border-t pt-3" style={{ borderColor: "var(--border)" }}>
                <summary className="cursor-pointer text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
                  View all gates
                </summary>
                <div className="mt-3 space-y-2">
                  {item.gates.map((gate) => (
                    <div key={gate.name} className="rounded-lg border p-2.5" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg)" }}>
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
                          {GATE_LABEL[gate.name]}
                        </span>
                        <Badge tone={gateTone(gate.disposition)}>{humanize(gate.disposition)}</Badge>
                      </div>
                      <p className="mt-1 text-[11px] leading-4" style={{ color: "var(--text-primary)" }}>{gate.headline}</p>
                      {gate.evidence.slice(0, 2).map((evidence) => (
                        <p key={evidence} className="mt-1 text-[10px] leading-4" style={{ color: "var(--text-secondary)" }}>{evidence}</p>
                      ))}
                    </div>
                  ))}
                </div>
              </details>
            </GlassCard>
          );
        })}
      </div>
    </section>
  );
}
