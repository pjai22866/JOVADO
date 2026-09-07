import { ReactNode } from "react";

/** Solid, opaque tile — no blur, flat surface. Used for the market
 * overview blocks (delivery, institutional score, sector RS, regime):
 * supporting context, deliberately visually demoted relative to the
 * glass KPI row. */
export function SolidTile({
  children,
  className = "",
  onClick,
}: {
  children: ReactNode;
  className?: string;
  onClick?: () => void;
}) {
  return (
    <div
      className={`rounded-2xl border p-5 ${onClick ? "cursor-pointer transition-colors hover:border-[color-mix(in_srgb,var(--accent-up)_45%,var(--border))]" : ""} ${className}`}
      style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
      onClick={onClick}
    >
      {children}
    </div>
  );
}
