import react from "@vitejs/plugin-react";
import { randomUUID } from "node:crypto";
import { appendFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { AccessToken, RoomAgentDispatch, RoomConfiguration } from "livekit-server-sdk";
import { loadEnv, type Plugin } from "vite";
import { defineConfig } from "vitest/config";

const REPO = fileURLToPath(new URL("../../..", import.meta.url));
const LOOPBACK = new Set(["127.0.0.1", "::1", "::ffff:127.0.0.1"]);
const BENCH_DIR = `${REPO}/avatar-assets/renders/bench`;

/**
 * Dev server only: GET /token gives the demo page a room token that also dispatches the agent
 * worker ("avatar"). The LiveKit key and secret stay on this machine (.env.local at the repo root);
 * the page only sees a token for one new room, valid for 30 minutes.
 */
function devToken(): Plugin {
  return {
    name: "avatar-dev-token",
    apply: "serve",
    configureServer(server) {
      const env = loadEnv("development", REPO, "LIVEKIT_");
      // The phone fps test posts its result here, so a device with no DevTools (an emulator, a
      // borrowed phone) still reports back. One small JSON line per run, in renders/ (not in git).
      server.middlewares.use("/bench-result", (req, res) => {
        if (req.method !== "POST") {
          res.statusCode = 405;
          res.end();
          return;
        }
        let body = "";
        req.on("data", (part: Buffer) => {
          body += part.toString();
          if (body.length > 20_000) req.destroy();
        });
        req.on("end", () => {
          try {
            const result = JSON.parse(body) as Record<string, unknown>;
            const line = JSON.stringify({ at: new Date().toISOString(), from: req.socket.remoteAddress, ...result });
            mkdirSync(BENCH_DIR, { recursive: true });
            appendFileSync(`${BENCH_DIR}/results.jsonl`, `${line}\n`);
            res.statusCode = 204;
          } catch {
            res.statusCode = 400;
          }
          res.end();
        });
      });
      server.middlewares.use("/token", async (req, res) => {
        // The page may be served on the local network for the phone fps test; tokens (which start
        // agent sessions on this LiveKit project) go to this machine only.
        if (!LOOPBACK.has(req.socket.remoteAddress ?? "")) {
          res.statusCode = 403;
          res.end("talking is only available on this machine (127.0.0.1)");
          return;
        }
        if (!env.LIVEKIT_URL || !env.LIVEKIT_API_KEY || !env.LIVEKIT_API_SECRET) {
          res.statusCode = 500;
          res.end("LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET are not all in .env.local");
          return;
        }
        const room = `demo-${randomUUID().slice(0, 8)}`;
        const token = new AccessToken(env.LIVEKIT_API_KEY, env.LIVEKIT_API_SECRET, { identity: "demo-user", ttl: "30m" });
        token.addGrant({ room, roomJoin: true, canPublish: true, canSubscribe: true });
        token.roomConfig = new RoomConfiguration({ agents: [new RoomAgentDispatch({ agentName: "avatar" })] });
        res.setHeader("content-type", "application/json");
        res.end(JSON.stringify({ url: env.LIVEKIT_URL, token: await token.toJwt(), room }));
      });
    },
  };
}

// The demo page reads AV-01's export straight from the asset folder (run export_web.py first).
export default defineConfig({
  plugins: [react(), devToken()],
  publicDir: "../../assets/avatars/AV-01_Amara/export",
  build: { copyPublicDir: false },
  test: { include: ["test/**/*.test.ts"] },
});
