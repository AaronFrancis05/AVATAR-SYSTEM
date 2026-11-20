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
};

export default config;
