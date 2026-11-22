import Link from "next/link";
import { DeliveryShortlistSection } from "@/components/scan/DeliveryShortlistSection";

export default function DeliveryShortlistPage() {
  return <main className="mx-auto max-w-[1800px] space-y-5 px-6 py-8"><Link href="/scan" className="inline-flex min-h-10 items-center text-sm" style={{color:"var(--accent-up-text)"}}>← Scan</Link><DeliveryShortlistSection /></main>;
}
