import type { MetadataRoute } from "next";
import { indexable, PRIVATE_PATHS, siteUrl } from "@/server/seo";

// Production: crawl the public site, not the signed-in app or the API. The OpenAPI document stays
// open because /docs/api renders from it. Previews: nothing.
export default function robots(): MetadataRoute.Robots {
  if (!indexable()) return { rules: { userAgent: "*", disallow: "/" } };
  return {
    rules: { userAgent: "*", allow: ["/", "/api/v1/openapi.json"], disallow: PRIVATE_PATHS },
    sitemap: `${siteUrl()}/sitemap.xml`,
    host: siteUrl(),
  };
}
