import type { Metadata } from "next";
import { Archivo, Work_Sans } from "next/font/google";
import "./globals.css";
import { TopNav } from "@/components/layout/TopNav";
import { TickerStrip } from "@/components/layout/TickerStrip";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

const archivo = Archivo({
  variable: "--font-archivo",
  subsets: ["latin"],
});

const workSans = Work_Sans({
  variable: "--font-work-sans",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "JOVADO",
  description: "India-first trading research, scanning, and decision-support dashboard.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${archivo.variable} ${workSans.variable} h-full antialiased`} suppressHydrationWarning>
      <head>
        {/* Runs before paint — sets data-theme from localStorage so there's
            no flash of the wrong theme on load. */}
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-full flex flex-col">
        <a className="skip-link" href="#main-content">
          Skip to main content
        </a>
        <TopNav />
        <TickerStrip />
        <main id="main-content" className="flex-1" tabIndex={-1}>
          {children}
        </main>
      </body>
    </html>
  );
}
