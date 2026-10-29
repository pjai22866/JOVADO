import { FinancialHistoryHealth } from "@/components/data-health/FinancialHistoryHealth";
import { DataHealthDesk } from "@/components/data-health/DataHealthDesk";
import { HomeFeedHealth } from "@/components/data-health/HomeFeedHealth";

export default function DataHealthPage() {
  return <><DataHealthDesk /><HomeFeedHealth /><FinancialHistoryHealth /></>;
}
