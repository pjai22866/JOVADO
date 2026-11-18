import type { Metadata } from "next";
import Script from "next/script";
import "./globals.css";
import { TopNav } from "@/components/layout/TopNav";
import { TickerStrip } from "@/components/layout/TickerStrip";
import { NavigationProgress } from "@/components/layout/NavigationProgress";
import { BackToTopButton } from "@/components/layout/BackToTopButton";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = {
  title: { default: "TradON", template: "%s | TradON" },
  applicationName: "TradON",
  description: "India-first trading research, scanning, and decision-support dashboard.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased" suppressHydrationWarning>
      <body className="min-h-full flex flex-col">
        {/* Runs before hydration, preventing a flash of the stored theme. */}
        <Script id="jovado-theme-init" strategy="beforeInteractive">
          {THEME_INIT_SCRIPT}
        </Script>
        <a className="skip-link" href="#main-content">
          Skip to main content
        </a>
        <NavigationProgress />
        <TopNav />
        <TickerStrip />
        <main id="main-content" className="flex-1" tabIndex={-1}>
          {children}
        </main>
        <BackToTopButton />
      </body>
    </html>
  );
}
