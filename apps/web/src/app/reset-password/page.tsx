import { redirect } from "next/navigation";
import { NOINDEX } from "@/server/seo";
import { mfaState, userClient } from "@/server/session";
import s from "../_app/app.module.css";
import { NewPasswordForm } from "../_auth/auth-forms";
import { AuthShell } from "../_auth/auth-shell";
import a from "../_auth/auth.module.css";

export const metadata = { title: "Choose a new password", robots: NOINDEX };
export const dynamic = "force-dynamic";

// Reached from the reset email through /auth/callback, which leaves a short recovery session.
export default async function ResetPage() {
  const supabase = await userClient();
  const { data } = await supabase.auth.getUser();
  if (!data.user) redirect("/forgot-password?error=link");
  const mfa = await mfaState(supabase);
  if (mfa.hasFactor && mfa.current !== "aal2") redirect("/login/mfa?next=/reset-password");
  return (
    <AuthShell tint="sand" note={["Signed out elsewhere", "Saving a new password ends your sessions on other devices."]}>
      <h1 className={`${s.head} ${a.title}`}>Choose a new password</h1>
      <p className={a.sub}>For {data.user.email}.</p>
      <NewPasswordForm email={data.user.email} />
    </AuthShell>
  );
}
