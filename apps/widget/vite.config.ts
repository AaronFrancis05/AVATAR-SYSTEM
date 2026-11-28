import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// The embed widget as one classic script (FR-DEV-01: one script tag), with React, three.js and
// LiveKit bundled in. Served by the web app at /widget/v1.js (apps/web prebuild; git-ignored).
export default defineConfig({
  plugins: [react()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    lib: { entry: fileURLToPath(new URL("src/widget.tsx", import.meta.url)), formats: ["iife"], name: "AvatarWidget",
      fileName: () => "v1.js" },
    outDir: fileURLToPath(new URL("../web/public/widget", import.meta.url)),
    emptyOutDir: true,
    sourcemap: false,
  },
  test: { include: ["test/**/*.test.ts"] },
});
