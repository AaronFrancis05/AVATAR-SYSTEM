import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseEnv } from "node:util";
import { defineConfig } from "vitest/config";

// The live suite (test/api.live.test.ts) needs the Supabase and LiveKit keys from the repo's
// .env.local; the unit tests need nothing from it.
const ENV_FILE = fileURLToPath(new URL("../../.env.local", import.meta.url));
const env = existsSync(ENV_FILE) ? (parseEnv(readFileSync(ENV_FILE, "utf8")) as Record<string, string>) : {};

export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    env,
    testTimeout: 30_000,
    hookTimeout: 60_000,
  },
});
