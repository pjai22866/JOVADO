// Scan Hub (approved 2026-08-27) -- deliberately its OWN small
// component, not a fork of indices/IndexTile.tsx via a `kind` prop.
// IndexTile carries index-specific fields (chgPct-based color direction,
// an advancing/declining breadth bar, a heat-dot strip) that don't map
// to "scanner name + match count" -- forcing a scanner through that
// shape would mean passing null/undefined for most of its props, the
// same coupling IndexTile's own header comment already rejected when
// explaining why it doesn't reuse SolidTile. This mirrors IndexTile's
// overall visual language (rounded-lg, left accent border, hover lift)
// with its own minimal prop set instead.
//
// matchCount === null means "not built yet" -- dimmed/disabled, same
// convention ScanSubTabs.tsx used for its old "Multi-TF scanner" dimmed
// tab (opacity 0.55, click shows a text notice instead of opening
// anything). This round, ALL 22 tiles are in that state (21 My Scanners
// + Multi-TF Scanner folded in) -- no scan-counts endpoint needed yet
// since there's nothing real to count.
export function ScanTile({
  name,
  matchCount,
  active,
  onClick,
}: {
  name: string;
  matchCount: number | null;
  active: boolean;
  onClick: () => void;
}) {
  const comingSoon = matchCount === null;
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex flex-col justify-center gap-1 rounded-lg py-2.5 pl-3.5 pr-3 text-left transition-transform hover:-translate-y-px"
      style={{
        backgroundColor: comingSoon ? "var(--surface)" : "color-mix(in srgb, var(--accent-up) 8%, var(--surface))",
        borderLeft: `3px solid ${comingSoon ? "var(--border)" : "var(--accent-up)"}`,
        opacity: comingSoon ? 0.55 : 1,
        boxShadow: active ? "0 0 0 1px var(--accent-up)" : "none",
      }}
    >
      <div
        className="overflow-hidden text-ellipsis whitespace-nowrap text-xs font-semibold leading-tight"
        style={{ color: "var(--text-primary)" }}
      >
        {name}
      </div>
      <div className="text-[10px]" style={{ color: "var(--text-secondary)" }}>
        {comingSoon ? "Coming soon" : `${matchCount} match${matchCount === 1 ? "" : "es"}`}
      </div>
    </button>
  );
}
