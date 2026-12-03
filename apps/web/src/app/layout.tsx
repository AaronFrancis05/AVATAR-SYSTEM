import { Archivo, Atkinson_Hyperlegible } from "next/font/google";
import type { ReactNode } from "react";
import { SessionSync } from "./_auth/session-sync";
import type { Metadata } from "next";
import { indexable, jsonLdHtml, SITE_DESCRIPTION, SITE_NAME, siteJsonLd, siteUrl } from "@/server/seo";
import { CookieNotice } from "./_landing/cookie-notice";
import "./globals.css";

// Defaults for every page (src/server/seo.ts). Pages add their own description and canonical;
// relative URLs resolve against metadataBase. Previews answer noindex.
export const metadata: Metadata = {
  metadataBase: new URL(siteUrl()),
  title: { default: SITE_NAME, template: `%s · ${SITE_NAME}` },
  description: SITE_DESCRIPTION,
  applicationName: SITE_NAME,
  creator: SITE_NAME,
  publisher: SITE_NAME,
  openGraph: { type: "website", siteName: SITE_NAME, title: SITE_NAME, description: SITE_DESCRIPTION },
  twitter: { card: "summary_large_image", title: SITE_NAME, description: SITE_DESCRIPTION },
  robots: indexable()
    ? { index: true, follow: true, googleBot: { index: true, follow: true, "max-image-preview": "large", "max-snippet": -1 } }
    : { index: false, follow: false },
  formatDetection: { telephone: false, email: false, address: false },
};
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
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdHtml(siteJsonLd()) }} />
        {children}
        <CookieNotice />
        <SessionSync />
      </body>
    </html>
  );
}
