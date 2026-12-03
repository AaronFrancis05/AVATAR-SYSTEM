import type { MetadataRoute } from "next";
import { sitemapEntries } from "@/server/seo";

// Public pages only, most important first (src/server/seo.ts). No lastModified: a build date on
// every page would tell crawlers nothing true.
export default function sitemap(): MetadataRoute.Sitemap {
  return sitemapEntries();
}
