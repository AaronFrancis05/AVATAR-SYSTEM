import { Archivo, Atkinson_Hyperlegible } from "next/font/google";
import type { ReactNode } from "react";
import { SessionSync } from "./_auth/session-sync";
import { CookieNotice } from "./_landing/cookie-notice";
import "./globals.css";

export const metadata = { title: { default: "Remwa Avatars", template: "%s · Remwa Avatars" } };
// viewport-fit=cover lets fixed bars pad themselves clear of the iPhone home indicator.
export const viewport = { width: "device-width", initialScale: 1, viewportFit: "cover", themeColor: "#eeebe5" };

const head = Archivo({ subsets: ["latin"], variable: "--font-head", axes: ["wdth"] });
const body = Atkinson_Hyperlegible({ subsets: ["latin"], weight: ["400", "700"], variable: "--font-body" });

// The landing page is v3 (approved 2026-11-19); the full dashboard is a later step (PLAN.md).
// The cookie notice sits on every page (Aaron, 2026-11-17). The API lives under /api/v1.
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${head.variable} ${body.variable}`}>
      <body>
        {children}
        <CookieNotice />
        <SessionSync />
      </body>
    </html>
  );
}
