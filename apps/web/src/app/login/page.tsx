import { redirect } from "next/navigation";
import { enabledProviders, safeNext } from "@/server/auth-policy";
import { pageMeta } from "@/server/seo";
import { mfaState, userClient } from "@/server/session";
import s from "../_app/app.module.css";
import { ProviderButtons, SignInForm } from "../_auth/auth-forms";
import { AuthLegal, AuthShell } from "../_auth/auth-shell";
import a from "../_auth/auth.module.css";

export const metadata = pageMeta({
  title: "Sign in",
  path: "/login",
  description:
    "Sign in to Remwa Avatars with your email, an emailed link, or your Google or GitHub account.",
});
export const dynamic = "force-dynamic";

const ERRORS: Record<string, string> = {
  link: "That link has expired or was already used. Ask for a new one.",
  provider: "Signing in with that provider did not finish. Try again, or use your email.",
};

// `elsewhere` comes from SessionGuard: an open page found its session ended by another tab or
// device (sign out, sign out on all devices, a password reset).
const SIGNED_OUT: Record<string, string> = {
  elsewhere: "You were signed out in another tab or on another device. Sign in again to carry on.",
};

export default async function LoginPage({ searchParams }: {
  searchParams: Promise<{ error?: string; next?: string; signed_out?: string }>;
}) {
  const { error, next, signed_out } = await searchParams;
  const supabase = await userClient();
  const { data } = await supabase.auth.getUser();
  if (data.user) {
    const mfa = await mfaState(supabase);
    redirect(mfa.hasFactor && mfa.current !== "aal2" ? "/login/mfa" : safeNext(next));
  }
  const back = next ? safeNext(next) : undefined;
  return (
    <AuthShell tint="sky" note={["Your avatars are waiting", "Sign in to talk live, render videos and manage your keys."]}>
      <h1 className={`${s.head} ${a.title}`}>Sign in</h1>
      <p className={a.sub}>Welcome back to Remwa Avatars.</p>
      {error && ERRORS[error] && <p className={s.notice} role="alert">{ERRORS[error]}</p>}
      {signed_out && <p className={s.notice} role="status">{Object.hasOwn(SIGNED_OUT, signed_out) ? SIGNED_OUT[signed_out] : "You are signed out."}</p>}
      <ProviderButtons providers={enabledProviders()} next={back} verb="Continue" />
      <SignInForm next={back} />
      <p className={a.switch}>New here? <a className={a.link} href="/signup">Create an account</a></p>
      <AuthLegal />
    </AuthShell>
  );
}
