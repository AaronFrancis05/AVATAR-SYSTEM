import type { Metadata, MetadataRoute } from "next";

// Search metadata in one place: the root layout, sitemap.ts, robots.ts and the share image read it.
// Facts only from the pages themselves (PRODUCT.md): no customers, address or social profiles are
// claimed until they exist.

export const SITE_NAME = "Remwa Avatars";
export const SITE_TAGLINE = "Talking avatars in Luganda, Swahili and English";
export const SITE_DESCRIPTION =
  "AI avatars that teach, inform, present and serve customers out loud, with captions, in Luganda, Swahili and English.";

/** The shared link preview, src/app/opengraph-image.tsx. */
export const OG_IMAGE = { url: "/opengraph-image", width: 1200, height: 630, alt: `${SITE_NAME}: ${SITE_TAGLINE}` };

/** Canonical origin: SITE_URL when set, else Vercel's production domain, else local dev. */
export function siteUrl(): string {
  if (process.env.SITE_URL) return new URL(process.env.SITE_URL).origin;
  const vercel = process.env.VERCEL_PROJECT_PRODUCTION_URL;
  if (vercel) return `https://${vercel}`;
  return "http://localhost:3000";
}

/**
 * Only production is open to search engines. Vercel previews (and the preview alias) answer
 * noindex and Disallow: /, so they never compete with the real domain for the same pages.
 */
export function indexable(): boolean {
  const env = process.env.VERCEL_ENV;
  return env ? env === "production" : process.env.NODE_ENV === "production";
}

/** Public pages, most important first. The sitemap lists them in this order. */
export const PUBLIC_PAGES: { path: string; priority: number }[] = [
  { path: "/", priority: 1.0 },
  { path: "/pricing", priority: 0.9 },
  { path: "/start", priority: 0.8 },
  { path: "/docs/api", priority: 0.7 },
  { path: "/signup", priority: 0.6 },
  { path: "/privacy", priority: 0.4 },
  { path: "/report", priority: 0.4 },
  { path: "/login", priority: 0.3 },
];

/** Signed-in app and machine routes: crawlers stay out. Noindex pages stay crawlable so the tag is seen. */
export const PRIVATE_PATHS = ["/dashboard", "/welcome", "/auth/", "/api/"];

export const LANGUAGES = [
  { "@type": "Language", name: "English", alternateName: "en" },
  { "@type": "Language", name: "Luganda", alternateName: "lg" },
  { "@type": "Language", name: "Swahili", alternateName: "sw" },
];

/** Organization and WebSite structured data for every page; Google uses it for the site name and logo. */
export function siteJsonLd() {
  const url = siteUrl();
  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Organization",
        "@id": `${url}/#organization`,
        name: SITE_NAME,
        url,
        // Google asks for a raster logo of at least 112 px; the apple icon is the mark at 180 px.
        logo: { "@type": "ImageObject", url: `${url}/apple-icon.png`, width: 180, height: 180 },
        description: SITE_DESCRIPTION,
        knowsLanguage: LANGUAGES,
      },
      {
        "@type": "WebSite",
        "@id": `${url}/#website`,
        name: SITE_NAME,
        alternateName: "Remwa",
        url,
        inLanguage: "en",
        publisher: { "@id": `${url}/#organization` },
      },
    ],
  };
}

/** The product itself, on the home page. The pilot is free, as the pricing page says. */
export function productJsonLd() {
  const url = siteUrl();
  return {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    "@id": `${url}/#product`,
    name: SITE_NAME,
    url,
    description: SITE_DESCRIPTION,
    applicationCategory: "BusinessApplication",
    operatingSystem: "Web",
    availableLanguage: LANGUAGES,
    publisher: { "@id": `${url}/#organization` },
    offers: {
      "@type": "Offer",
      name: "Pilot",
      price: "0",
      priceCurrency: "USD",
      url: `${url}/pricing`,
      description: "30 minutes of live talk and 5 minutes of video every month during the pilot.",
    },
  };
}

/**
 * A public page's metadata: title, description, canonical URL, and the same title and description
 * on link previews. Next replaces (does not merge) a parent's openGraph, so siteName and the image
 * are repeated: without them child pages lost og:image (seen in a production build, 2026-12-03).
 */
export function pageMeta(p: { title: string; description: string; path: string; absoluteTitle?: boolean }): Metadata {
  const shareTitle = p.absoluteTitle ? p.title : `${p.title} · ${SITE_NAME}`;
  return {
    title: p.absoluteTitle ? { absolute: p.title } : p.title,
    description: p.description,
    alternates: { canonical: p.path },
    openGraph: {
      type: "website", siteName: SITE_NAME, url: p.path, title: shareTitle, description: p.description, images: [OG_IMAGE],
    },
    twitter: { card: "summary_large_image", title: shareTitle, description: p.description, images: [OG_IMAGE] },
  };
}

/** Account and one-off pages: keep out of search, still follow links. */
export const NOINDEX: Metadata["robots"] = { index: false, follow: true };

/** JSON-LD as a script body; "<" escaped so page text can never close the tag (Next JSON-LD guide). */
export function jsonLdHtml(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}

export function sitemapEntries(): MetadataRoute.Sitemap {
  const url = siteUrl();
  return PUBLIC_PAGES.map((p) => ({ url: p.path === "/" ? url : `${url}${p.path}`, priority: p.priority }));
}
