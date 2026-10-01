export default function HeatmapsLoading() {
  return (
    <div className="mx-auto max-w-[1800px] space-y-6 px-4 py-6 md:px-6 md:py-8" aria-busy="true" aria-label="Loading heatmaps">
      <div className="h-20 max-w-3xl animate-pulse rounded-xl" style={{ backgroundColor: "var(--surface)" }} />
      <div className="h-44 animate-pulse rounded-2xl" style={{ backgroundColor: "var(--surface)" }} />
    </div>
  );
}
