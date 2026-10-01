import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type { DailyCandleContextInfo } from "@/types/stock-profile";

function humanize(value: string): string {
  return value.replaceAll("_", " ").toLowerCase().replace(/(^|\s)\S/g, (letter) => letter.toUpperCase());
}

function directionTone(direction: "BULLISH" | "BEARISH" | "NEUTRAL"): BadgeTone {
  if (direction === "BULLISH") return "up";
  if (direction === "BEARISH") return "down";
  return "neutral";
}

function percentage(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function DailyCandleContextCard({ context }: { context: DailyCandleContextInfo }) {
  const { anatomy, primary_pattern: primaryPattern } = context;

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Daily candle context
          </p>
          <h3 className="mt-1 font-[family-name:var(--font-heading)] text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            Candle formation · confirmed close only
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={context.status === "READY" ? "up" : context.status === "STALE" ? "warning" : "dim"}>
            {context.status}
          </Badge>
          <Badge tone="dim">Through {context.confirmed_through ?? "unavailable"}</Badge>
        </div>
      </div>

      {anatomy ? (
        <div className="mt-4 grid grid-cols-2 gap-3 border-y py-4 sm:grid-cols-3 lg:grid-cols-6" style={{ borderColor: "var(--border)" }}>
          <Metric label="Direction" value={humanize(anatomy.direction)} tone={directionTone(anatomy.direction)} />
          <Metric label="Body" value={humanize(anatomy.body_class)} />
          <Metric label="Body / range" value={percentage(anatomy.body_ratio)} />
          <Metric label="Upper wick" value={percentage(anatomy.upper_wick_ratio)} />
          <Metric label="Lower wick" value={percentage(anatomy.lower_wick_ratio)} />
          <Metric label="Range / ATR" value={anatomy.range_atr === null ? "—" : `${anatomy.range_atr.toFixed(2)}×`} />
        </div>
      ) : (
        <p className="mt-4 text-sm" style={{ color: "var(--text-secondary)" }}>
          {context.reason ?? "Daily candle anatomy is unavailable."}
        </p>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-[1.35fr_1fr]">
        <div className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-muted)" }}>
          <p className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Latest confirmed pattern
          </p>
          {primaryPattern ? (
            <>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Badge tone={directionTone(primaryPattern.direction)}>{humanize(primaryPattern.direction)}</Badge>
                <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
                  {humanize(primaryPattern.pattern)}
                </span>
              </div>
              <p className="mt-2 text-xs tabular-nums" style={{ color: "var(--text-secondary)" }}>
                Occurred {primaryPattern.occurred_at} · confirmed {primaryPattern.confirmed_at}
              </p>
              {primaryPattern.evidence.length > 0 && (
                <ul className="mt-3 space-y-1 text-xs leading-5" style={{ color: "var(--text-primary)" }}>
                  {primaryPattern.evidence.map((item) => (
                    <li key={item} className="flex gap-2">
                      <span aria-hidden="true" style={{ color: "var(--accent-up-text)" }}>•</span>
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>
              No confirmed named pattern is active in the available Daily history.
            </p>
          )}
        </div>

        <div className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-muted)" }}>
          <p className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Developing preview
          </p>
          {context.developing_patterns.length > 0 ? (
            <div className="mt-2 flex flex-wrap gap-2">
              {context.developing_patterns.map((pattern) => (
                <Badge key={pattern} tone="warning">Provisional · {humanize(pattern)}</Badge>
              ))}
            </div>
          ) : (
            <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>
              No provisional Daily pattern is forming.
            </p>
          )}
          <p className="mt-3 text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            Candle context supports the research view. It does not authorize an entry without level, trend and risk confirmation.
          </p>
        </div>
      </div>
    </GlassCard>
  );
}

function Metric({ label, value, tone }: { label: string; value: string; tone?: BadgeTone }) {
  return (
    <div>
      <p className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>{label}</p>
      <div className="mt-1 text-sm font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>
        {tone ? <Badge tone={tone}>{value}</Badge> : value}
      </div>
    </div>
  );
}
