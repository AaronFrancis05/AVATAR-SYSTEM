import { redirect } from "next/navigation";
import { accountTag } from "@/server/auth-policy";
import { membership } from "@/server/dashboard";
import { platformOrgId } from "@/server/db";
import { env } from "@/server/env";
import { NOINDEX } from "@/server/seo";
import { requireUser } from "@/server/session";
import { catalog, portrait } from "@/server/workspace";
import { SessionGuard } from "../_auth/session-sync";
import { WelcomeFlow } from "./welcome-flow";

export const metadata = { title: "Welcome", robots: NOINDEX };
export const dynamic = "force-dynamic";

// Sign-up welcome flow (onboarding B, Figma "Welcome 1 of 4" to "4 of 4"), after the first sign-in.
export default async function WelcomePage() {
  const { user, who } = await requireUser();
  if (await membership(user, who.id)) redirect("/dashboard");
  const { avatars } = await catalog(await platformOrgId());
  const stock = avatars.filter((a) => a.type === "stock").map((a) => ({
    id: a.id, name: a.name, ready: a.status === "ready", portrait: portrait(a), spec: a.spec,
  }));
  return (
    <>
      <SessionGuard acct={accountTag(env.supabaseSecretKey, who.id)} />
      <WelcomeFlow avatars={stock} />
    </>
  );
}
