import { Archivo, Atkinson_Hyperlegible } from "next/font/google";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata = { title: { default: "Avatar Platform", template: "%s · Avatar Platform" } };

const head = Archivo({ subsets: ["latin"], variable: "--font-head", axes: ["wdth"] });
const body = Atkinson_Hyperlegible({ subsets: ["latin"], weight: ["400", "700"], variable: "--font-body" });

// The public site and the full dashboard are later steps (PLAN.md). The API lives under /api/v1.
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${head.variable} ${body.variable}`}>
      <body>{children}</body>
    </html>
  );
}
