import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { DashboardUser, UserDb } from "./dashboard";
import { env } from "./env";

/** The signed-in dashboard user's Supabase client, from the session cookies. */
export async function userClient(): Promise<UserDb> {
  const store = await cookies();
  return createServerClient(env.supabaseUrl, env.supabasePublishableKey, {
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

/** The verified user, or a redirect to sign-in. getUser() checks the token with Supabase. */
export async function requireUser(): Promise<{ user: UserDb; who: DashboardUser }> {
  const user = await userClient();
  const { data } = await user.auth.getUser();
  if (!data.user) redirect("/login");
  return { user, who: { id: data.user.id, email: data.user.email, email_confirmed_at: data.user.email_confirmed_at } };
}
