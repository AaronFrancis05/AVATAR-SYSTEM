import { redirect } from "next/navigation";
import { safeNext } from "@/server/auth-policy";
import { NOINDEX } from "@/server/seo";
import { mfaState, userClient } from "@/server/session";
import s from "../../_app/app.module.css";
import { MfaForm } from "../../_auth/auth-forms";
import { AuthShell } from "../../_auth/auth-shell";
import a from "../../_auth/auth.module.css";

export const metadata = { title: "Two-step check", robots: NOINDEX };
export const dynamic = "force-dynamic";

// Second factor after the password, email link or provider sign-in (session is aal1 until then).
export default async function MfaPage({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  const { next } = await searchParams;
  const supabase = await userClient();
  const { data } = await supabase.auth.getUser();
  if (!data.user) redirect("/login");
  const mfa = await mfaState(supabase);
  if (!mfa.hasFactor || mfa.current === "aal2") redirect(safeNext(next));
  return (
    <AuthShell tint="sky" note={["Two-step check", "Your account uses an authenticator app, so a stolen password alone is not enough."]}>
      <h1 className={`${s.head} ${a.title}`}>Enter your code</h1>
      <p className={a.sub}>Open your authenticator app and enter the 6-digit code for Remwa Avatars ({data.user.email}).</p>
      <MfaForm next={next ? safeNext(next) : undefined} />
      <form action="/auth/signout" method="post">
        <button type="submit" className={`${s.btn} ${s.ghost} ${s.sm}`}>Cancel and sign out</button>
      </form>
      <p className={a.hint}>Lost your device? Contact your organisation's owner, or write to us from your account's email address.</p>
    </AuthShell>
  );
}
