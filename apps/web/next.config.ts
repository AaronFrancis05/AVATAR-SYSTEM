import { loadEnvConfig } from "@next/env";
import type { NextConfig } from "next";
import { fileURLToPath } from "node:url";

// Secrets live in one .env.local at the repo root (CLAUDE.md). On Vercel they come from the
// project's environment variables instead and this finds no file.
const REPO = fileURLToPath(new URL("../..", import.meta.url));
// Next has already loaded (and cached) apps/web's env files, of which there are none; reload
// from the repo root, or the cached empty result comes back.
loadEnvConfig(REPO, process.env.NODE_ENV !== "production", undefined, true);

const config: NextConfig = {
  outputFileTracingRoot: REPO,
  poweredByHeader: false,
  // The live-talk player and its viseme protocol are workspace packages shipped as TypeScript source.
  transpilePackages: ["@avatar/player", "@avatar/protocol"],
  // Security headers on every response (NFR-SEC-01). Not framed by other sites (clickjacking on the
  // sign-in and consent screens); the microphone and camera only for this site (live talk, consent).
  async headers() {
    // The embed widget, web SDK and avatar files are loaded by customers' pages (FR-DEV-01): any
    // site may fetch them (no cookies are sent or read). v1 keeps its name across releases, so
    // browsers check back within 5 minutes.
    const embed = (maxAge: number) => [
      { key: "Access-Control-Allow-Origin", value: "*" },
      { key: "Cross-Origin-Resource-Policy", value: "cross-origin" },
      { key: "Cache-Control", value: `public, max-age=${maxAge}` },
    ];
    return [{
      source: "/widget/:path*", headers: embed(300),
    }, {
      source: "/sdk/:path*", headers: embed(300),
    }, {
      source: "/avatars/:path*", headers: embed(3600),
    }, {
      // The API reference's Scalar build (scripts/copy-scalar.mjs): the path holds the version, so
      // browsers may keep it for a year.
      source: "/vendor/scalar/:path*",
      headers: [{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }],
    }, {
      source: "/:path*",
      headers: [
        { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(self), microphone=(self), geolocation=(), payment=(), usb=()" },
        { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'" },
      ],
    }];
  },
};

export default config;
