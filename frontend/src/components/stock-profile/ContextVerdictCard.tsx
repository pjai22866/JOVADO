import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { GlassCard } from "@/components/ui/GlassCard";
import type { ContextVerdictInfo } from "@/types/stock-profile";

function directionTone(direction: ContextVerdictInfo["direction"]): BadgeTone {
  if (direction === "BULLISH") return "up";
  if (direction === "BEARISH") return "down";
  if (direction === "UNAVAILABLE") return "dim";
  return "neutral";
}

function alignmentTone(alignment: ContextVerdictInfo["trend_alignment"]): BadgeTone {
  if (alignment === "CONFIRMS") return "up";
  if (alignment === "CONTRADICTS") return "warning";
  if (alignment === "UNAVAILABLE") return "dim";
  return "neutral";
}

export function ContextVerdictContent({
  verdict,
  showEvidence = false,
  compact = false,
}: {
  verdict: ContextVerdictInfo;
  showEvidence?: boolean;
  compact?: boolean;
}) {
  const tone = directionTone(verdict.direction);
  const headlineColor = tone === "up"
    ? "var(--accent-up-text)"
    : tone === "down"
      ? "var(--down-text)"
      : "var(--text-primary)";

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={tone}>{verdict.direction}</Badge>
        <Badge tone={alignmentTone(verdict.trend_alignment)}>
          {verdict.trend_alignment === "NEUTRAL" ? "CONTEXT" : verdict.trend_alignment}
        </Badge>
        {verdict.status !== "READY" && (
          <Badge tone={verdict.status === "STALE" ? "warning" : "dim"}>{verdict.status}</Badge>
        )}
      </div>

      <h3
        className="mt-3 font-[family-name:var(--font-heading)] text-lg font-semibold leading-tight"
        style={{ color: headlineColor }}
      >
        {verdict.headline}
      </h3>
      <p className="mt-1 text-sm leading-5" style={{ color: "var(--text-secondary)" }}>
        {verdict.summary}
      </p>

      {!compact && <div
        className="mt-4 grid grid-cols-1 gap-3 border-t pt-3 text-xs sm:grid-cols-3"
        style={{ borderColor: "var(--border)" }}
      >
        <div>
          <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Frame
          </div>
          <div className="mt-1 font-medium" style={{ color: "var(--text-primary)" }}>
            {verdict.timeframe} · confirmed close
          </div>
        </div>
        <div>
          <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Trend alignment
          </div>
          <div className="mt-1 font-medium" style={{ color: "var(--text-primary)" }}>
            {verdict.trend_alignment.replaceAll("_", " ")}
          </div>
        </div>
        <div>
          <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Data through
          </div>
          <div className="mt-1 font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
            {verdict.confirmed_through ?? "Unavailable"}
          </div>
        </div>
      </div>}

      {showEvidence && (
        <div className="mt-4 space-y-3">
          <p className="text-xs leading-5" style={{ color: "var(--text-secondary)" }}>
            {verdict.trend_alignment_summary}
          </p>
          {verdict.evidence.length > 0 && (
            <ul className="space-y-1.5 text-xs leading-5" style={{ color: "var(--text-primary)" }}>
              {verdict.evidence.map((item) => (
                <li key={item} className="flex gap-2">
                  <span aria-hidden="true" style={{ color: "var(--accent-up-text)" }}>•</span>
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="text-[10px] leading-4" style={{ color: "var(--text-secondary)" }}>
            {verdict.role}
          </p>
        </div>
      )}
    </div>
  );
}

export function ContextVerdictCard({
  title,
  verdict,
}: {
  title: string;
  verdict: ContextVerdictInfo;
}) {
  const glow = verdict.direction === "BULLISH" ? "teal" : verdict.direction === "BEARISH" ? "red" : "none";
  return (
    <GlassCard glow={glow}>
      <div className="mb-3 text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
        {title}
      </div>
      <ContextVerdictContent verdict={verdict} showEvidence />
    </GlassCard>
  );
}
