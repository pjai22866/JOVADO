import { TelegramAlertsDesk } from "@/components/notifications/TelegramAlertsDesk";

import { LocalReportsPanel } from "@/components/notifications/LocalReportsPanel";

export default function AlertsPage() {
  return <><LocalReportsPanel /><TelegramAlertsDesk /></>;
}
