"use server";

import { redirect } from "next/navigation";
import { clientIp, LIMITS, overLimit, siteOrigin } from "@/server/auth-guard";
import {
  breachCount, Email, enabledProviders, type OAuthProvider, passwordProblem, safeNext, TotpCode,
} from "@/server/auth-policy";
import { mfaState, userClient } from "@/server/session";

// Sign-in screens (FR-AUTH-01). Every answer that could tell a stranger whether an address has an
// account reads the same either way (account enumeration), and every screen is rate-limited per
// client IP and per account (auth-guard.ts) on top of Supabase's own limits.

export type AuthState = { error?: string; sent?: string; field?: "email" | "password" | "code"; adult?: boolean };

const TOO_MANY = "Too many attempts. Wait 15 minutes and try again.";
const GENERIC = "Something went wrong. Try again in a minute.";

const callback = async (next: string) =>
  `${await siteOrigin()}/auth/callback?next=${encodeURIComponent(safeNext(next))}`;

/** After a first factor: on to the code step if this account has one, else where it was going. */
async function afterFirstFactor(next: string): Promise<never> {
  const mfa = await mfaState(await userClient());
  if (mfa.hasFactor && mfa.current !== "aal2") redirect(`/login/mfa?next=${encodeURIComponent(safeNext(next))}`);
  redirect(safeNext(next));
}

export async function signInWithPassword(_: AuthState, form: FormData): Promise<AuthState> {
  const email = Email.safeParse(form.get("email"));
  const password = String(form.get("password") ?? "");
  if (!email.success) return { error: "Enter a valid email address.", field: "email" };
  if (!password) return { error: "Enter your password.", field: "password" };
  if (await overLimit(...LIMITS.signIn(await clientIp(), email.data))) return { error: TOO_MANY };
  const supabase = await userClient();
  const { error } = await supabase.auth.signInWithPassword({ email: email.data, password });
  if (error) {
    // Only someone who knows the password learns the address is unconfirmed.
    if (error.code === "email_not_confirmed") {
      return { error: "Confirm your email address first. Use the link we sent when you signed up, or sign in with an email link." };
    }
    if (error.status === 429) return { error: TOO_MANY };
    return { error: "That email and password do not match an account.", field: "password" };
  }
  return afterFirstFactor(String(form.get("next") ?? ""));
}

export async function signUp(_: AuthState, form: FormData): Promise<AuthState> {
  const email = Email.safeParse(form.get("email"));
  const password = String(form.get("password") ?? "");
  const adult = form.get("adult") === "yes";
  const fail = (error: string, field?: AuthState["field"]): AuthState => ({ error, field, adult });
  if (!email.success) return fail("Enter a valid email address.", "email");
  if (!adult) return fail("Confirm that you are 18 or older to create an account.");
  const problem = passwordProblem(password, email.data);
  if (problem) return fail(problem, "password");
  if (await overLimit(...LIMITS.emailSend(await clientIp(), email.data))) return fail(TOO_MANY);
  const breached = await breachCount(password);
  if (breached && breached > 0) {
    return fail("That password has appeared in a data breach elsewhere, so attackers try it. Choose another.", "password");
  }
  const supabase = await userClient();
  const { data, error } = await supabase.auth.signUp({
    email: email.data,
    password,
    options: {
      emailRedirectTo: await callback("/welcome"),
      // Which privacy notice the person saw when they signed up (GDPR art. 7(1), DPPA s. 7).
      data: { privacy_notice: "2026-11-20", adult_confirmed_at: new Date().toISOString() },
    },
  });
  if (error && error.status === 429) return fail(TOO_MANY);
  if (error && error.code !== "user_already_exists") {
    if (error.code === "weak_password") return fail("Choose a longer, less common password.", "password");
    return fail(GENERIC);
  }
  // With "Confirm email" on, Supabase never returns a session here. If it ever does, the
  // address is unproven (FR-AUTH-01 says verified first), so drop it.
  if (data?.session) await supabase.auth.signOut({ scope: "local" });
  return { sent: email.data };
}

/** The email link: kept for people without a password, and as the fallback when one is lost. */
export async function sendSignInLink(_: AuthState, form: FormData): Promise<AuthState> {
  const email = Email.safeParse(form.get("email"));
  if (!email.success) return { error: "Enter a valid email address.", field: "email" };
  if (await overLimit(...LIMITS.emailSend(await clientIp(), email.data))) return { error: TOO_MANY };
  const supabase = await userClient();
  const { error } = await supabase.auth.signInWithOtp({
    email: email.data,
    // Existing accounts only: new people sign up, where they see the notice and confirm their age.
    options: { emailRedirectTo: await callback(String(form.get("next") ?? "")), shouldCreateUser: false },
  });
  if (error?.status === 429) return { error: TOO_MANY };
  // An unknown address gets the same answer (no account enumeration).
  return { sent: email.data };
}

export async function requestPasswordReset(_: AuthState, form: FormData): Promise<AuthState> {
  const email = Email.safeParse(form.get("email"));
  if (!email.success) return { error: "Enter a valid email address.", field: "email" };
  if (await overLimit(...LIMITS.emailSend(await clientIp(), email.data))) return { error: TOO_MANY };
  const supabase = await userClient();
  const { error } = await supabase.auth.resetPasswordForEmail(email.data, { redirectTo: await callback("/reset-password") });
  if (error?.status === 429) return { error: TOO_MANY };
  return { sent: email.data };
}

/** Sets a new password from the reset link's session, then ends every other session. */
export async function setNewPassword(_: AuthState, form: FormData): Promise<AuthState> {
  const supabase = await userClient();
  const { data: who } = await supabase.auth.getUser();
  if (!who.user) return { error: "Your reset link has expired. Ask for a new one." };
  const mfa = await mfaState(supabase);
  if (mfa.hasFactor && mfa.current !== "aal2") redirect("/login/mfa?next=/reset-password");
  const password = String(form.get("password") ?? "");
  const problem = passwordProblem(password, who.user.email);
  if (problem) return { error: problem, field: "password" };
  if (await overLimit(...LIMITS.signIn(await clientIp(), who.user.id))) return { error: TOO_MANY };
  const breached = await breachCount(password);
  if (breached && breached > 0) {
    return { error: "That password has appeared in a data breach elsewhere, so attackers try it. Choose another.", field: "password" };
  }
  const { error } = await supabase.auth.updateUser({ password });
  if (error) {
    if (error.code === "same_password") return { error: "Choose a password you have not used here before.", field: "password" };
    if (error.code === "weak_password") return { error: "Choose a longer, less common password.", field: "password" };
    if (error.code === "reauthentication_needed") return { error: "For safety, sign in again before changing your password." };
    return { error: GENERIC };
  }
  await supabase.auth.signOut({ scope: "others" });
  redirect("/dashboard?password=changed");
}

export async function signInWithProvider(form: FormData): Promise<void> {
  const provider = String(form.get("provider")) as OAuthProvider;
  if (!enabledProviders().includes(provider)) redirect("/login?error=provider");
  const supabase = await userClient();
  const { data, error } = await supabase.auth.signInWithOAuth({
    provider,
    // PKCE: the verifier stays in an HttpOnly cookie here; the code comes back to /auth/callback.
    options: { redirectTo: await callback(String(form.get("next") ?? "")), skipBrowserRedirect: true },
  });
  if (error || !data.url) redirect("/login?error=provider");
  redirect(data.url);
}

export async function verifyMfa(_: AuthState, form: FormData): Promise<AuthState> {
  const code = TotpCode.safeParse(String(form.get("code") ?? ""));
  if (!code.success) return { error: code.error.issues[0]?.message, field: "code" };
  const supabase = await userClient();
  const { data: who } = await supabase.auth.getUser();
  if (!who.user) redirect("/login");
  if (await overLimit(...LIMITS.mfa(await clientIp(), who.user.id))) return { error: TOO_MANY };
  const { data: factors } = await supabase.auth.mfa.listFactors();
  const factor = factors?.totp.find((f) => f.status === "verified");
  if (!factor) redirect("/dashboard/security");
  const { error } = await supabase.auth.mfa.challengeAndVerify({ factorId: factor.id, code: code.data });
  if (error) return { error: "That code did not work. Codes change every 30 seconds; try the current one.", field: "code" };
  redirect(safeNext(String(form.get("next") ?? "")));
}
