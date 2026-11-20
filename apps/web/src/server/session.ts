import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { AUTH_COOKIE_OPTIONS } from "./auth-cookies";
import { mfaRequiredFor } from "./auth-policy";
import { type DashboardUser, membership, type UserDb } from "./dashboard";
import { env } from "./env";

/** The signed-in dashboard user's Supabase client, from the session cookies. */
export async function userClient(): Promise<UserDb> {
  const store = await cookies();
  return createServerClient(env.supabaseUrl, env.supabasePublishableKey, {
    cookieOptions: AUTH_COOKIE_OPTIONS,
    cookies: {
      getAll: () => store.getAll(),
      setAll: (list) => {
        try {
          for (const { name, value, options } of list) store.set(name, value, options);
        } catch {
          // Server components cannot set cookies; the proxy refreshes the session instead.
        }
      },
    },
  });
}

export type MfaState = { current: "aal1" | "aal2"; hasFactor: boolean };

/** The session's assurance level, read from the access token getUser() has just verified. */
export async function mfaState(user: UserDb): Promise<MfaState> {
  const { data } = await user.auth.mfa.getAuthenticatorAssuranceLevel();
  return { current: data?.currentLevel === "aal2" ? "aal2" : "aal1", hasFactor: data?.nextLevel === "aal2" };
}

/**
 * The verified user, or a redirect. getUser() checks the token with Supabase. Then the second
 * factor (FR-AUTH-01, Aaron 2026-11-20): anyone who set one up must use it on each sign-in, and
 * owners and admins must set one up before they reach anything else. `mfaSetup` is only for the
 * pages where that happens.
 */
export async function requireUser(opts: { mfaSetup?: boolean } = {})
  : Promise<{ user: UserDb; who: DashboardUser; mfa: MfaState }> {
  const user = await userClient();
  const { data } = await user.auth.getUser();
  if (!data.user) redirect("/login");
  const who = { id: data.user.id, email: data.user.email, email_confirmed_at: data.user.email_confirmed_at };
  const mfa = await mfaState(user);
  if (mfa.hasFactor && mfa.current !== "aal2") redirect("/login/mfa");
  if (!opts.mfaSetup && !mfa.hasFactor) {
    const m = await membership(user, who.id);
    if (mfaRequiredFor(m?.role)) redirect("/dashboard/security?required=1");
  }
  return { user, who, mfa };
}
