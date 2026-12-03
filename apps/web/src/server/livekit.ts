import { AccessToken, AgentDispatchClient, RoomAgentDispatch, RoomConfiguration, RoomServiceClient, TokenVerifier } from "livekit-server-sdk";
import { env } from "./env";

/** How long a client token can be used to join (FR-AUTH-04). LiveKit renews it once joined. */
export const CLIENT_TOKEN_TTL_S = 600;
/** The worker's agent name (services/agent). */
// AGENT_NAME lets a local worker take a test call without the hosted one picking it up.
export const AGENT_NAME = process.env.AGENT_NAME || "avatar";

/** The browser's identity in the room; anyone else in it is the agent. */
const END_USER = "end-user";

export function roomName(sessionId: string): string {
  return `session-${sessionId}`;
}

/**
 * A token for the end user's browser: joins one room only, and dispatches the avatar agent with
 * the session and persona it serves. The browser never sees an API key or the LiveKit secret.
 */
export async function clientToken(o: { sessionId: string; personaId: string; room: string }): Promise<{ token: string; expiresAt: string }> {
  const at = new AccessToken(env.livekitApiKey, env.livekitApiSecret, { identity: END_USER, ttl: CLIENT_TOKEN_TTL_S });
  at.addGrant({ room: o.room, roomJoin: true, canPublish: true, canSubscribe: true, canPublishData: true });
  at.roomConfig = new RoomConfiguration({
    agents: [new RoomAgentDispatch({ agentName: AGENT_NAME,
      metadata: JSON.stringify({ session_id: o.sessionId, persona_id: o.personaId }) })],
  });
  const token = await at.toJwt();
  return { token, expiresAt: new Date(Date.now() + CLIENT_TOKEN_TTL_S * 1000).toISOString() };
}

/**
 * Reads a client token this server signed (clientToken): its room, and the session and persona in
 * its agent dispatch. Null when the signature, expiry or contents are wrong, so a browser can
 * prove which room is its own without an API key.
 */
export async function readClientToken(token: string): Promise<{ room: string; sessionId: string; personaId: string } | null> {
  try {
    const claims = await new TokenVerifier(env.livekitApiKey, env.livekitApiSecret).verify(token);
    const room = claims.video?.room;
    const agents = (claims.roomConfig as { agents?: { agentName?: string; metadata?: string }[] } | undefined)?.agents ?? [];
    const meta = JSON.parse(agents.find((a) => a.agentName === AGENT_NAME)?.metadata ?? "null") as
      { session_id?: unknown; persona_id?: unknown } | null;
    if (!room || typeof meta?.session_id !== "string" || typeof meta.persona_id !== "string") return null;
    return { room, sessionId: meta.session_id, personaId: meta.persona_id };
  } catch {
    return null;
  }
}

/**
 * Asks for the agent again in a room it has not joined. On 2026-12-03 the hosted agent had slept
 * 5 days and the token's dispatch never woke it, while a later dispatch did. If the agent is
 * already in the room this does nothing, so a slow first dispatch cannot bring a second agent;
 * otherwise the pending dispatch is dropped and a new one with the same session and persona made.
 */
export async function redispatchAgent(o: { sessionId: string; personaId: string; room: string }): Promise<"present" | "dispatched"> {
  const host = env.livekitUrl.replace(/^ws/, "http");
  const rooms = new RoomServiceClient(host, env.livekitApiKey, env.livekitApiSecret);
  const people = await rooms.listParticipants(o.room);
  if (people.some((p) => p.identity !== END_USER)) return "present";
  const agents = new AgentDispatchClient(host, env.livekitApiKey, env.livekitApiSecret);
  for (const d of await agents.listDispatch(o.room)) {
    if (d.agentName === AGENT_NAME) await agents.deleteDispatch(d.id, o.room);
  }
  await agents.createDispatch(o.room, AGENT_NAME, {
    metadata: JSON.stringify({ session_id: o.sessionId, persona_id: o.personaId }),
  });
  return "dispatched";
}

const CLOSE_TIMEOUT_MS = 5000;

/**
 * Closes the room, which disconnects the user and the agent. A room never joined is fine, and
 * a LiveKit call that hangs is given up after 5 s: ending a session must not wait on it (the
 * room also closes itself once empty).
 */
export async function closeRoom(room: string): Promise<void> {
  const host = env.livekitUrl.replace(/^ws/, "http");
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    await Promise.race([
      new RoomServiceClient(host, env.livekitApiKey, env.livekitApiSecret).deleteRoom(room),
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`no answer in ${CLOSE_TIMEOUT_MS} ms`)), CLOSE_TIMEOUT_MS); }),
    ]);
  } catch (e) {
    const status = (e as { status?: number }).status;
    if (status !== 404) console.warn("closing LiveKit room failed", room, e instanceof Error ? e.message : e);
  } finally {
    clearTimeout(timer);
  }
}
