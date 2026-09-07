import { Badge } from "@/components/ui/Badge";
import type { VolumeProfile, VolumeProfileLevel } from "@/types/stock-profile";

function LevelRow({ label, level, tone }: { label: string; level: VolumeProfileLevel; tone: "up" | "down" }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 py-1 text-xs">
      <span className="w-6 shrink-0" style={{ color: "var(--text-secondary)" }}>
        {label}
      </span>
      <span className="font-medium tabular-nums" style={{ color: "var(--text-primary)" }}>
        ₹{level.price.toFixed(2)}
      </span>
      {level.is_poc && <Badge tone={tone}>POC</Badge>}
      {level.delivery_backed && <Badge tone="neutral">Deliv-backed</Badge>}
    </div>
  );
}

export function VolumeProfileSummary({ profile }: { profile: VolumeProfile }) {
  if (profile.bins.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Not enough price history for a volume profile.
      </p>
    );
  }

  const { resistance, current, support } = profile.support_resistance;

  return (
    <div>
      {current && (
        <div className="mb-4 flex flex-col items-center gap-1 rounded-lg py-3" style={{ backgroundColor: "var(--accent-dim)" }}>
          <span className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Current
          </span>
          <span className="text-lg font-semibold tabular-nums" style={{ color: "var(--text-primary)" }}>
            ₹{current.price.toFixed(2)}
          </span>
        </div>
      )}

      <div className="grid grid-cols-2 gap-4">
        <div>
          <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Resistance
          </div>
          {resistance.length === 0 ? (
            <div className="py-1 text-xs" style={{ color: "var(--text-secondary)" }}>
              —
            </div>
          ) : (
            resistance.map((r, i) => <LevelRow key={`r-${r.price}`} label={`R${i + 1}`} level={r} tone="down" />)
          )}
        </div>

        <div>
          <div className="text-[10px] font-medium uppercase tracking-wider" style={{ color: "var(--text-secondary)" }}>
            Support
          </div>
          {support.length === 0 ? (
            <div className="py-1 text-xs" style={{ color: "var(--text-secondary)" }}>
              —
            </div>
          ) : (
            support.map((s, i) => <LevelRow key={`s-${s.price}`} label={`S${i + 1}`} level={s} tone="up" />)
          )}
        </div>
      </div>
    </div>
  );
}
