import type { DrawingPersistence } from "./useDrawingTools";

export function DrawingPersistenceStatus({ persistence }: { persistence: DrawingPersistence }) {
  const color = persistence.status === "error" ? "var(--down-text)" : persistence.status === "saved" ? "var(--accent-up-text)" : "var(--text-secondary)";
  return (
    <span className="inline-flex min-h-8 items-center gap-2 text-[11px]" role="status" aria-live="polite" style={{ color }}>
      <span>{persistence.message}</span>
      {persistence.status === "error" && (
        <button
          type="button"
          onClick={persistence.retry}
          className="rounded-full border px-2.5 py-1 font-semibold"
          style={{ borderColor: "var(--border)", color: "var(--text-primary)" }}
        >
          Retry
        </button>
      )}
    </span>
  );
}
