export function FoNotEligible({ symbol }: { symbol: string }) {
  return (
    <div className="flex flex-col items-center gap-2 py-10 text-center">
      <span className="text-3xl">📌</span>
      <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
        {symbol} is not in the F&amp;O segment
      </div>
      <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
        Only ~216 NSE stocks are F&amp;O eligible — this is a cash-only stock.
      </div>
    </div>
  );
}
