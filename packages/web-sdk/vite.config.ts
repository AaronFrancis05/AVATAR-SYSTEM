import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// One ES module for a script tag or a bundler (FR-DEV-01), served by the web app at /sdk/v1.js
// (apps/web prebuild; the output is git-ignored). livekit-client is bundled in.
export default defineConfig({
  build: {
    lib: { entry: fileURLToPath(new URL("src/index.ts", import.meta.url)), formats: ["es"], fileName: () => "v1.js" },
    outDir: fileURLToPath(new URL("../../apps/web/public/sdk", import.meta.url)),
    emptyOutDir: true,
    sourcemap: false,
  },
  test: { include: ["test/**/*.test.ts"] },
});
