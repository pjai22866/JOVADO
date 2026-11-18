"use client";

export default function ResearchProfileError({ reset }: { reset: () => void }) {
  return (
    <main className="mx-auto max-w-3xl px-6 py-16">
      <div className="rounded-2xl border p-6" style={{ borderColor: "var(--down)", backgroundColor: "var(--surface)" }}>
        <p className="text-[10px] font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--down-text)" }}>Research unavailable</p>
        <h1 className="mt-2 text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Research page could not load this time.</h1>
        <p className="mt-2 text-sm" style={{ color: "var(--text-secondary)" }}>Check that TradON backend and Upstox connection are running, then retry. Your confirmed-candle analysis is not changed by the live quote display.</p>
        <button type="button" onClick={reset} className="mt-4 rounded-lg border px-4 py-2 text-sm font-semibold" style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}>Try again</button>
      </div>
    </main>
  );
}
