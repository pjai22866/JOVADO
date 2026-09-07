// Extracted from PriceChart.tsx (2026-08-21) -- generic, presentational,
// zero PriceChart-specific logic, now shared with QuickLookChart's own
// indicator toggle dropdown rather than duplicated.
export function IndicatorCheckbox({
  label,
  checked,
  onChange,
  disabled = false,
}: {
  label: string;
  checked: boolean;
  onChange?: () => void;
  disabled?: boolean;
}) {
  return (
    <label
      className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-xs"
      style={{ color: disabled ? "var(--text-secondary)" : "var(--text-primary)", opacity: disabled ? 0.5 : 1, cursor: disabled ? "not-allowed" : "pointer" }}
      title={disabled ? "Coming soon" : undefined}
    >
      <input type="checkbox" checked={checked} disabled={disabled} onChange={onChange} className="h-3.5 w-3.5" />
      {label}
    </label>
  );
}
