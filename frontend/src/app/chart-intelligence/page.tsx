import { redirect } from "next/navigation";

export default async function ChartIntelligencePage({ searchParams }: { searchParams: Promise<{ symbol?: string | string[] }> }) {
  const value = (await searchParams).symbol;
  const symbol = (Array.isArray(value) ? value[0] : value)?.trim().toUpperCase();
  redirect(symbol && /^[A-Z0-9&.-]{1,64}$/.test(symbol)
    ? `/trend-analyzer?symbol=${encodeURIComponent(symbol)}` : "/trend-analyzer");
}
