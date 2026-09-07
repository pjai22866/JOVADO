import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { NiftyRelative, SeasonalEdge } from "@/types/stock-profile";

const EDGE_LABEL: Record<SeasonalEdge, string> = { GENUINE: "Genuine", MARGINAL: "Marginal", NONE: "No edge" };
const EDGE_TONE: Record<SeasonalEdge, BadgeTone> = { GENUINE: "up", MARGINAL: "dim", NONE: "down" };

function retColor(v: number): string {
  return v >= 0 ? "var(--accent-up-text)" : "var(--down-text)";
}

export function NiftyRelativeTable({ data, currentMonth }: { data: NiftyRelative; currentMonth: number }) {
  if (!data.available || data.months.length === 0) {
    return (
      <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
        Nifty monthly data not available.
      </p>
    );
  }

  return (
    <div>
      {/* max-h + overflow-y-auto: 12 rows was tall enough to dominate the
          page. Header cells (not thead/tr) get position:sticky — the most
          reliable place to put it cross-browser — with their own opaque
          background so scrolling rows don't show through underneath. */}
      <div className="max-h-72 overflow-y-auto overflow-x-auto rounded-xl border" style={{ borderColor: "var(--border)" }}>
        <table className="w-full min-w-[480px] border-collapse text-sm">
          <thead>
            <tr>
              {["Month", "Stock", "Nifty", "Alpha", "Edge"].map((h) => (
                <th
                  key={h}
                  className="sticky top-0 z-10 px-3 py-2 text-left text-[10px] font-medium uppercase tracking-wider"
                  style={{ color: "var(--text-secondary)", backgroundColor: "var(--accent-dim)" }}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.months.map((m) => {
              const isCurrent = m.month === currentMonth;
              return (
                <tr key={m.month} style={{ backgroundColor: isCurrent ? "var(--accent-dim)" : "transparent" }}>
                  <td className="border-t px-3 py-2" style={{ borderColor: "var(--border)", color: "var(--text-primary)", fontWeight: isCurrent ? 600 : 400 }}>
                    {/* inline-flex + gap instead of a bare inline margin —
                        an explicit gap can't collapse/overlap regardless
                        of surrounding inline-formatting context, unlike
                        text-node-then-margined-span. */}
                    <span className="inline-flex items-center gap-1.5">
                      <span>{m.month_name}</span>
                      {isCurrent && (
                        <span
                          className="shrink-0 rounded px-1.5 py-0.5 text-[9px] font-semibold"
                          style={{ backgroundColor: "var(--accent-up)", color: "var(--bg)" }}
                        >
                          NOW
                        </span>
                      )}
                    </span>
                  </td>
                  <td className="border-t px-3 py-2 tabular-nums" style={{ borderColor: "var(--border)", color: retColor(m.stock_avg) }}>
                    {m.stock_avg >= 0 ? "+" : ""}
                    {m.stock_avg.toFixed(1)}%
                  </td>
                  <td className="border-t px-3 py-2 tabular-nums" style={{ borderColor: "var(--border)", color: retColor(m.nifty_avg) }}>
                    {m.nifty_avg >= 0 ? "+" : ""}
                    {m.nifty_avg.toFixed(1)}%
                  </td>
                  <td className="border-t px-3 py-2 tabular-nums" style={{ borderColor: "var(--border)", color: retColor(m.alpha) }}>
                    {m.alpha >= 0 ? "+" : ""}
                    {m.alpha.toFixed(1)}%
                  </td>
                  <td className="border-t px-3 py-2" style={{ borderColor: "var(--border)" }}>
                    <Badge tone={EDGE_TONE[m.edge]}>{EDGE_LABEL[m.edge]}</Badge>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {data.avg_alpha !== null && (
        <div className="mt-3 rounded-lg p-3 text-sm" style={{ backgroundColor: "var(--accent-dim)", color: "var(--text-primary)" }}>
          Genuine edge in <strong>{data.genuine_count} of 12</strong> months
          {data.marginal_count > 0 && <> (marginal in {data.marginal_count} more)</>} · average alpha{" "}
          <strong style={{ color: retColor(data.avg_alpha) }}>
            {data.avg_alpha >= 0 ? "+" : ""}
            {data.avg_alpha.toFixed(1)}%
          </strong>{" "}
          across the year
        </div>
      )}
    </div>
  );
}
