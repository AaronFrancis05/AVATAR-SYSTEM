import { defineConfig } from "vitest/config";

// Each test builds a fresh PGlite database from every migration (about 4 s); under load that
// passed Vitest's 10 s hook default and the half-built database failed the next tests with
// "relation already exists".
export default defineConfig({
  test: { hookTimeout: 60_000, testTimeout: 30_000 },
});
