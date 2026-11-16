import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The demo page reads AV-01's export straight from the asset folder (run export_web.py first).
export default defineConfig({
  plugins: [react()],
  publicDir: "../../assets/avatars/AV-01_Amara/export",
  build: { copyPublicDir: false },
  test: { include: ["test/**/*.test.ts"] },
});
