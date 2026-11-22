"use client";

import { DeliveryShortlistSection } from "@/components/scan/DeliveryShortlistSection";
import { ScreenerLibrarySection } from "@/components/scan/ScreenerLibrarySection";
import { useState } from "react";
import { ScanSubTabs, type ScanTabLabel } from "@/components/scan/ScanSubTabs";
import { ScanHubSection } from "@/components/scan/ScanHubSection";
import { PatternAlertsSection } from "@/components/scan/PatternAlertsSection";
import { AccumulationSignalsSection } from "@/components/scan/AccumulationSignalsSection";
import { ScannerWorkspaceSection } from "@/components/scan/ScannerWorkspaceSection";
import { GcdCycleSection } from "@/components/scan/GcdCycleSection";

export default function ScanPage() {
  const [activeTab, setActiveTab] = useState<ScanTabLabel>("Screener");

  return (
    <div className="mx-auto max-w-[1800px] space-y-6 px-6 py-8">
      <h1 className="font-[family-name:var(--font-heading)] text-2xl font-bold" style={{ color: "var(--text-primary)" }}>
        Scan
      </h1>

      <ScanSubTabs activeTab={activeTab} onTabChange={setActiveTab} />

      {activeTab === "Screener" && <ScreenerLibrarySection />}
      {activeTab === "Delivery Shortlist" && <DeliveryShortlistSection />}
      {activeTab === "Scan Hub" && <ScanHubSection />}
      {activeTab === "GCD Cycles" && <GcdCycleSection />}
      {activeTab === "Scanner Workspace" && <ScannerWorkspaceSection />}
      {activeTab === "Pattern Alerts" && <PatternAlertsSection />}
      {activeTab === "Accumulation Signals" && <AccumulationSignalsSection />}
    </div>
  );
}
