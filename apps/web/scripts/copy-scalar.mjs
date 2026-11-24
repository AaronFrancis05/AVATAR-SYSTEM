// Copies Scalar's browser build into public/vendor/scalar/<version>/ for the API reference page
// (src/app/docs/api/route.ts). Served from our own domain because jsDelivr took 15 s, then over 60 s,
// to send the bundle from Uganda (2026-11-24). Runs before `next dev` and `next build`; the output is
// git-ignored. Source maps are left out.
import { copyFileSync, mkdirSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { join } from "node:path";

// The package exports no package.json, so read it from apps/web/node_modules (a pnpm link).
const pkgDir = join(import.meta.dirname, "..", "node_modules", "@scalar", "api-reference");
const { version } = JSON.parse(readFileSync(join(pkgDir, "package.json"), "utf8"));
const route = readFileSync(join(import.meta.dirname, "..", "src", "app", "docs", "api", "route.ts"), "utf8");
if (!route.includes(`const SCALAR_VERSION = "${version}"`)) {
  throw new Error(`docs/api/route.ts SCALAR_VERSION does not match @scalar/api-reference ${version}`);
}
const from = join(pkgDir, "dist", "browser");
const root = join(import.meta.dirname, "..", "public", "vendor", "scalar");
const to = join(root, version);

rmSync(root, { recursive: true, force: true });
mkdirSync(join(to, "chunks"), { recursive: true });
copyFileSync(join(from, "standalone.esm.js"), join(to, "standalone.esm.js"));
let files = 1;
for (const name of readdirSync(join(from, "chunks"))) {
  if (!name.endsWith(".js")) continue;
  copyFileSync(join(from, "chunks", name), join(to, "chunks", name));
  files++;
}
console.log(`scalar ${version}: ${files} files to public/vendor/scalar/${version}`);
