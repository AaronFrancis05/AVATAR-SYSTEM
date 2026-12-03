import { renderApiReference } from "@scalar/client-side-rendering";
import { indexable, SITE_NAME, siteUrl } from "@/server/seo";

// The REST v1 reference, read from /api/v1/openapi.json (FR-API-01). Scalar (MIT) renders it in the
// browser. Its ESM build is served from our own domain (scripts/copy-scalar.mjs): from jsDelivr the
// bundle took 15 s, then over 60 s, to reach Uganda (2026-11-24). The ESM build loads only the
// chunks the page uses.
// Must equal the @scalar/api-reference version in package.json; copy-scalar.mjs fails the build if not.
const SCALAR_VERSION = "1.77.0";
const BUNDLE = `/vendor/scalar/${SCALAR_VERSION}/standalone.esm.js`;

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
/* No credits on the site (Aaron, 2026-11-24): hide the sidebar's "Powered by Scalar" link. */
a[href*="scalar.com"] { display: none !important; }
`;

const HTML = renderApiReference({
  pageTitle: "API reference · Remwa Avatars",
  bundle: BUNDLE,
  config: {
    url: "/api/v1/openapi.json",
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
  },
});

// Scalar writes only a title, so search tags go in after it (src/server/seo.ts). Built per request
// because the canonical origin comes from the environment.
const DESCRIPTION =
  "Remwa Avatars REST API v1: create live avatar sessions and videos, manage personas and webhooks, with API keys for your own app.";

function withSearchTags(html: string): string {
  const url = `${siteUrl()}/docs/api`;
  const tags = [
    `<meta name="description" content="${DESCRIPTION}">`,
    `<link rel="canonical" href="${url}">`,
    `<meta property="og:type" content="website">`,
    `<meta property="og:site_name" content="${SITE_NAME}">`,
    `<meta property="og:title" content="API reference · ${SITE_NAME}">`,
    `<meta property="og:description" content="${DESCRIPTION}">`,
    `<meta property="og:url" content="${url}">`,
    `<meta property="og:image" content="${siteUrl()}/opengraph-image">`,
    `<meta name="twitter:card" content="summary_large_image">`,
    indexable() ? "" : `<meta name="robots" content="noindex, nofollow">`,
  ].join("");
  return html.replace("</title>", `</title>${tags}`);
}

export function GET(): Response {
  return new Response(withSearchTags(HTML), {
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "public, max-age=300" },
  });
}
