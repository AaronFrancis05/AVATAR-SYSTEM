import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { accountTag, hasSessionCookie, sessionView, unreachable, type SessionView } from "@/server/auth-policy";
import { membership } from "@/server/dashboard";
import { env } from "@/server/env";
import { mfaState, userClient } from "@/server/session";

export const dynamic = "force-dynamic";

const TIMEOUT_MS = 4000;

// Who is visiting (FR-AUTH-01): the public pages' header, and the session sync that keeps open
// tabs and other browsers in step (app/_auth/session-sync.tsx). The landing page stays static and
// cacheable; its header asks here after it loads. A route handler can write cookies, so an
// expired access token is refreshed here too. Same-origin reads only: CORS stops other sites.
export async function GET() {
  const reply = (view: SessionView) => NextResponse.json(view, {
    headers: { "Cache-Control": "private, no-store", Vary: "Cookie" },
  });
  const store = await cookies();
  if (!hasSessionCookie(store.getAll().map((c) => c.name))) return reply(sessionView({ user: false }));

  const check = async (): Promise<SessionView> => {
    const user = await userClient();
    const { data, error } = await user.auth.getUser();
    if (!data.user) return sessionView(unreachable(error) ? null : { user: false });
    const acct = accountTag(env.supabaseSecretKey, data.user.id);
    const mfa = await mfaState(user);
    if (mfa.hasFactor && mfa.current !== "aal2") return sessionView({ user: true, acct, mfaPending: true });
    return sessionView({ user: true, acct, member: !!(await membership(user, data.user.id)) });
  };
  const timeout = new Promise<SessionView>((done) => setTimeout(() => done(sessionView(null)), TIMEOUT_MS));
  try {
    return reply(await Promise.race([check(), timeout]));
  } catch (e) {
    console.error("session check failed", (e as Error)?.name);
    return reply(sessionView(null));
  }
}
