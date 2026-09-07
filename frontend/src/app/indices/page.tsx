"use client";

import { IndexTileGrid } from "@/components/indices/IndexTileGrid";

export default function IndicesPage() {
  return (
    <div className="mx-auto max-w-[1800px] space-y-6 px-6 py-8">
      <h1 className="font-[family-name:var(--font-heading)] text-2xl font-bold" style={{ color: "var(--text-primary)" }}>
        Indices
      </h1>

      <IndexTileGrid />
    </div>
  );
}
