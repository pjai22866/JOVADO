import Link from "next/link";

export function Breadcrumb({ symbol }: { symbol: string }) {
  return (
    <nav className="flex items-center gap-2 text-sm" style={{ color: "var(--text-secondary)" }}>
      <span>Research</span>
      <span>/</span>
      <Link href="/research/stock-profile" className="hover:underline" style={{ color: "var(--text-secondary)" }}>
        Stock Profile
      </Link>
      <span>/</span>
      <span style={{ color: "var(--text-primary)" }}>{symbol}</span>
    </nav>
  );
}
