import { randomUUID } from "node:crypto";
import { fileURLToPath } from "node:url";
import { AccessToken, RoomAgentDispatch, RoomConfiguration } from "livekit-server-sdk";
import { defineConfig, loadEnv, type Plugin } from "vite";

// A stand-in customer site for the widget (demo/index.html and inline.html), served on this machine
// only. Its POST /session does what a customer's server route does with POST /api/v1/sessions:
// it makes the session row (so the agent loads the persona, and the call is metered) and a client
// token for one room, the same way apps/web's createSession does, with the service role instead of
// an API key. Keys stay in .env.local. Build the widget first (pnpm build): the page loads
// /widget/v1.js and the avatar from apps/web/public, as a customer page loads them from our site.
const REPO = fileURLToPath(new URL("../..", import.meta.url));
const LOOPBACK = new Set(["127.0.0.1", "::1", "::ffff:127.0.0.1"]);

function demoSession(): Plugin {
  return {
    name: "widget-demo-session",
    apply: "serve",
    configureServer(server) {
      const env = loadEnv("development", REPO, "");
      server.middlewares.use("/session", async (req, res) => {
        const fail = (status: number, message: string) => {
          res.statusCode = status;
          res.setHeader("content-type", "application/json");
          res.end(JSON.stringify({ error: { message } }));
        };
        if (req.method !== "POST") return fail(405, "POST only");
        if (!LOOPBACK.has(req.socket.remoteAddress ?? "")) return fail(403, "this machine only");
        const persona = env.WIDGET_DEMO_PERSONA;
        if (!persona) return fail(500, "set WIDGET_DEMO_PERSONA (a persona ID) in .env.local");
        const headers = { apikey: env.SUPABASE_SECRET_KEY, authorization: `Bearer ${env.SUPABASE_SECRET_KEY}`,
          "content-type": "application/json" };
        const p = await fetch(`${env.SUPABASE_URL}/rest/v1/personas?id=eq.${encodeURIComponent(persona)}&select=org_id`, { headers });
        const [row] = (await p.json()) as { org_id: string }[];
        if (!row) return fail(404, "persona not found");
        const id = randomUUID();
        const room = `session-${id}`;
        const insert = await fetch(`${env.SUPABASE_URL}/rest/v1/sessions`, { method: "POST", headers,
          body: JSON.stringify({ id, org_id: row.org_id, persona_id: persona, mode: "3d", room, state: "waiting_for_client",
            end_user_ref: "widget-demo" }) });
        if (!insert.ok) {
          const body = (await insert.json().catch(() => ({}))) as { code?: string; message?: string };
          return fail(body.code === "PT402" ? 402 : 422, body.message ?? `session insert answered ${insert.status}`);
        }
        const at = new AccessToken(env.LIVEKIT_API_KEY, env.LIVEKIT_API_SECRET, { identity: "end-user", ttl: 600 });
        at.addGrant({ room, roomJoin: true, canPublish: true, canSubscribe: true, canPublishData: true });
        at.roomConfig = new RoomConfiguration({ agents: [new RoomAgentDispatch({ agentName: env.AGENT_NAME || "avatar",
          metadata: JSON.stringify({ session_id: id, persona_id: persona }) })] });
        res.statusCode = 201;
        res.setHeader("content-type", "application/json");
        res.end(JSON.stringify({ id, room, room_url: env.LIVEKIT_URL, client_token: await at.toJwt() }));
      });
    },
  };
}

export default defineConfig({
  root: fileURLToPath(new URL("demo", import.meta.url)),
  publicDir: fileURLToPath(new URL("../web/public", import.meta.url)),
  plugins: [demoSession()],
  server: { host: "127.0.0.1", port: 5180, strictPort: true },
});
