import { redirect } from "next/navigation";
import { enabledProviders } from "@/server/auth-policy";
import { pageMeta } from "@/server/seo";
import { userClient } from "@/server/session";
import s from "../_app/app.module.css";
import { ProviderButtons, SignUpForm } from "../_auth/auth-forms";
import { AuthLegal, AuthShell } from "../_auth/auth-shell";
import a from "../_auth/auth.module.css";

export const metadata = pageMeta({
  title: "Create account",
  path: "/signup",
  description:
    "Create a Remwa Avatars account, then set up your workspace and first talking avatar in about five minutes.",
});
export const dynamic = "force-dynamic";

// Sign-up (FR-AUTH-01, UC-01): email and password, or Google or GitHub. The address is confirmed
// before the workspace can be made (createOrganisation checks it), then the welcome flow runs.
export default async function SignUpPage() {
  const { data } = await (await userClient()).auth.getUser();
  if (data.user) redirect("/dashboard");
  return (
    <AuthShell tint="sage" note={["Free to start", "30 live minutes and 5 video minutes a month. No card needed."]}>
      <h1 className={`${s.head} ${a.title}`}>Create your account</h1>
      <p className={a.sub}>Then set up your workspace and first avatar in about five minutes.</p>
      <ProviderButtons providers={enabledProviders()} next="/welcome" verb="Sign up" />
      <SignUpForm />
      <p className={a.switch}>Already have an account? <a className={a.link} href="/login">Sign in</a></p>
      <AuthLegal signup />
    </AuthShell>
  );
}
