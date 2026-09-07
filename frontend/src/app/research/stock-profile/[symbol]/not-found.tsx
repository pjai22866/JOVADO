export default function SymbolNotFound() {
  return (
    <div className="mx-auto max-w-7xl px-6 py-16 text-center">
      <h1 className="font-[family-name:var(--font-heading)] text-2xl font-bold" style={{ color: "var(--text-primary)" }}>
        No data for that symbol
      </h1>
      <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>
        Check the spelling, or search for a different one above.
      </p>
    </div>
  );
}
