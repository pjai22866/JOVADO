export default function Loading() {
  return (
    <section className="mx-auto max-w-[1800px] space-y-5 px-6 py-8" aria-busy="true" aria-live="polite">
      <p className="text-sm font-medium" style={{ color: "var(--text-secondary)" }}>Loading JOVADO workspace…</p>
      <div className="animate-pulse rounded-2xl" style={{ height: 180, backgroundColor: "var(--surface)" }} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((item) => <div key={item} className="animate-pulse rounded-2xl" style={{ height: 140, backgroundColor: "var(--surface)" }} />)}
      </div>
    </section>
  );
}
