import { AccessToken, RoomAgentDispatch, RoomConfiguration, RoomServiceClient } from "livekit-server-sdk";
import { env } from "./env";

/** How long a client token can be used to join (FR-AUTH-04). LiveKit renews it once joined. */
export const CLIENT_TOKEN_TTL_S = 600;
/** The worker's agent name (services/agent). */
// AGENT_NAME lets a local worker take a test call without the hosted one picking it up.
export const AGENT_NAME = process.env.AGENT_NAME || "avatar";

export function roomName(sessionId: string): string {
  return `session-${sessionId}`;
}

/**
 * A token for the end user's browser: joins one room only, and dispatches the avatar agent with
 * the session and persona it serves. The browser never sees an API key or the LiveKit secret.
 */
export async function clientToken(o: { sessionId: string; personaId: string; room: string }): Promise<{ token: string; expiresAt: string }> {
  const at = new AccessToken(env.livekitApiKey, env.livekitApiSecret, { identity: "end-user", ttl: CLIENT_TOKEN_TTL_S });
  at.addGrant({ room: o.room, roomJoin: true, canPublish: true, canSubscribe: true, canPublishData: true });
  at.roomConfig = new RoomConfiguration({
    agents: [new RoomAgentDispatch({ agentName: AGENT_NAME,
      metadata: JSON.stringify({ session_id: o.sessionId, persona_id: o.personaId }) })],
  });
  const token = await at.toJwt();
  return { token, expiresAt: new Date(Date.now() + CLIENT_TOKEN_TTL_S * 1000).toISOString() };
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
