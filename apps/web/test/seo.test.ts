import { afterEach, describe, expect, it, vi } from "vitest";
import robots from "@/app/robots";
import sitemap from "@/app/sitemap";
import { indexable, jsonLdHtml, pageMeta, PRIVATE_PATHS, siteJsonLd, siteUrl } from "@/server/seo";

afterEach(() => vi.unstubAllEnvs());

describe("search metadata", () => {
  it("uses SITE_URL as the canonical origin, then Vercel's production domain", () => {
    vi.stubEnv("SITE_URL", "https://example.test/some/path");
    expect(siteUrl()).toBe("https://example.test");
    vi.stubEnv("SITE_URL", "");
    vi.stubEnv("VERCEL_PROJECT_PRODUCTION_URL", "avatars.example.test");
    expect(siteUrl()).toBe("https://avatars.example.test");
  });

  it("keeps Vercel previews out of search entirely", () => {
    vi.stubEnv("VERCEL_ENV", "preview");
    expect(indexable()).toBe(false);
    expect(robots()).toEqual({ rules: { userAgent: "*", disallow: "/" } });
  });

  it("lets production be crawled, minus the signed-in app and API, and points at the sitemap", () => {
    vi.stubEnv("VERCEL_ENV", "production");
    vi.stubEnv("SITE_URL", "https://example.test");
    const r = robots();
    const rule = Array.isArray(r.rules) ? r.rules[0] : r.rules;
    expect(rule.disallow).toEqual(PRIVATE_PATHS);
    expect(rule.allow).toContain("/api/v1/openapi.json");
    expect(r.sitemap).toBe("https://example.test/sitemap.xml");
  });

  it("lists public pages only, most important first", () => {
    vi.stubEnv("SITE_URL", "https://example.test");
    const s = sitemap();
    expect(s[0]).toEqual({ url: "https://example.test", priority: 1 });
    const priorities = s.map((e) => e.priority ?? 0);
    expect(priorities).toEqual([...priorities].sort((a, b) => b - a));
    for (const e of s) for (const p of PRIVATE_PATHS) expect(new URL(e.url).pathname.startsWith(p)).toBe(false);
  });

  it("gives a public page a canonical URL and a matching link-preview title", () => {
    const m = pageMeta({ title: "Pricing", path: "/pricing", description: "x".repeat(150) });
    expect(m.alternates?.canonical).toBe("/pricing");
    expect(m.openGraph).toMatchObject({ siteName: "Remwa Avatars", title: "Pricing · Remwa Avatars", url: "/pricing" });
    // A page's own openGraph replaces the root one, so the share image must be set again.
    expect(m.openGraph?.images).toEqual([expect.objectContaining({ url: "/opengraph-image", width: 1200 })]);
  });

  it("escapes < in structured data so it cannot close the script tag", () => {
    expect(jsonLdHtml({ a: "</script><script>alert(1)</script>" })).not.toContain("<");
    expect(siteJsonLd()["@graph"].map((n) => n["@type"])).toEqual(["Organization", "WebSite"]);
  });
});
