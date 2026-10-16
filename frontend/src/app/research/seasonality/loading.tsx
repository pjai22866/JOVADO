export default function SeasonalityLoading() {
  return (
    <main className="mx-auto max-w-[1800px] space-y-6 px-4 py-6 md:px-6 md:py-8" aria-label="Loading seasonality research">
      <div className="h-24 max-w-3xl animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} />
      <div className="h-64 animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} />
    </main>
  );
}
