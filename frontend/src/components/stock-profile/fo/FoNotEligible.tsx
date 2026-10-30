export function FoNotEligible({ symbol }: { symbol: string }) {
  return (
    <div className="flex flex-col items-center gap-2 py-10 text-center">
      <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
        No current imported F&amp;O record for {symbol}
      </div>
      <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
        Check data coverage and current contract eligibility in Data Health. Missing data does not prove that a stock is cash-only.
      </div>
    </div>
  );
}
