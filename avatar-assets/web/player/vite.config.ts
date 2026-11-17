import react from "@vitejs/plugin-react";
import { randomUUID } from "node:crypto";
import { fileURLToPath } from "node:url";
import { AccessToken, RoomAgentDispatch, RoomConfiguration } from "livekit-server-sdk";
import { loadEnv, type Plugin } from "vite";
import { defineConfig } from "vitest/config";

const REPO = fileURLToPath(new URL("../../..", import.meta.url));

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
      server.middlewares.use("/token", async (_req, res) => {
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
