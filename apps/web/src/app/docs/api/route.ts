import { ApiReference } from "@scalar/nextjs-api-reference";

// The REST v1 reference, read from /api/v1/openapi.json (FR-API-01). Scalar (MIT) renders it in the
// browser; its bundle is pinned so the page does not change under us when Scalar releases.
const CDN = "https://cdn.jsdelivr.net/npm/@scalar/api-reference@1.77.0";

// The site's light tinted look (globals.css, landing.module.css): no dark mode, Archivo headings,
// Atkinson Hyperlegible text.
const CSS = `
@import url("https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..800&family=Atkinson+Hyperlegible:wght@400;700&display=swap");
.light-mode {
  --scalar-font: "Atkinson Hyperlegible", system-ui, sans-serif;
  --scalar-font-code: ui-monospace, "Cascadia Code", Menlo, monospace;
  --scalar-color-1: #14181f;
  --scalar-color-2: #4a5260;
  --scalar-color-3: #6b7280;
  --scalar-color-accent: #1f4fd8;
  --scalar-background-1: #f8f6f2;
  --scalar-background-2: #eeebe5;
  --scalar-background-3: #e4e0d8;
  --scalar-background-accent: #1f4fd81a;
  --scalar-border-color: #dcd7cd;
  --scalar-radius: 10px;
  --scalar-radius-lg: 16px;
}
.light-mode .t-doc__sidebar { --scalar-sidebar-background-1: #eeebe5; }
h1, h2, h3, .section-header { font-family: "Archivo", system-ui, sans-serif; letter-spacing: -0.01em; }
`;

export const GET = ApiReference(
  {
    url: "/api/v1/openapi.json",
    pageTitle: "API reference · Remwa Avatars",
    favicon: "/icon.svg",
    theme: "none",
    customCss: CSS,
    withDefaultFonts: false,
    forceDarkModeState: "light",
    hideDarkModeToggle: true,
    hideClientButton: true,
    showDeveloperTools: "never",
    telemetry: false,
    agent: { disabled: true },
    documentDownloadType: "json",
    authentication: { preferredSecurityScheme: "apiKey" },
    defaultHttpClient: { targetKey: "shell", clientKey: "curl" },
    cdn: CDN,
  },
  { headers: { "Cache-Control": "public, max-age=300" } },
);
