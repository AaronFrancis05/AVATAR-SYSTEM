import { NOINDEX } from "@/server/seo";
import s from "../_app/app.module.css";
import { ForgotForm } from "../_auth/auth-forms";
import { AuthShell } from "../_auth/auth-shell";
import a from "../_auth/auth.module.css";

export const metadata = { title: "Reset your password", robots: NOINDEX };

export default async function ForgotPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  return (
    <AuthShell tint="sand" note={["Locked out?", "A reset link signs you out everywhere else once the new password is saved."]}>
      <h1 className={`${s.head} ${a.title}`}>Reset your password</h1>
      <p className={a.sub}>Enter the email you sign in with. We send a link to choose a new password.</p>
      {error === "link" && <p className={s.notice} role="alert">That reset link has expired or was already used. Ask for a new one.</p>}
      <ForgotForm />
      <p className={a.switch}><a className={a.link} href="/login">Back to sign in</a></p>
    </AuthShell>
  );
}
