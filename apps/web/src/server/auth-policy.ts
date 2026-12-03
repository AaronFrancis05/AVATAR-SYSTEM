import { createHash, createHmac } from "node:crypto";
import { z } from "zod";

// Rules for the sign-in screens (FR-AUTH-01), kept free of Next.js so they are unit-tested.
// Password rules follow NIST SP 800-63B (rev. 4): length and a breached-password check, no
// composition rules, no forced expiry. 72 is bcrypt's limit, which Supabase uses.

export const PASSWORD_MIN = 12;
export const PASSWORD_MAX = 72;

export const Email = z.string().trim().toLowerCase().pipe(z.email("Enter a valid email address.").max(254));

export const NewPassword = z.string()
  .min(PASSWORD_MIN, `Use at least ${PASSWORD_MIN} characters.`)
  .refine((p) => new TextEncoder().encode(p).length <= PASSWORD_MAX, `Use ${PASSWORD_MAX} bytes or fewer.`)
  .refine((p) => p.trim().length > 0, "A password cannot be only spaces.");

/** A new password must not contain the email's name part or repeat one character. */
export function passwordProblem(password: string, email?: string): string | null {
  const parsed = NewPassword.safeParse(password);
  if (!parsed.success) return parsed.error.issues[0]?.message ?? "Choose a different password.";
  if (/^(.)\1+$/.test(password)) return "That password is one character repeated. Choose another.";
  const local = email?.split("@")[0]?.toLowerCase();
  if (local && local.length >= 4 && password.toLowerCase().includes(local)) {
    return "Your password must not contain your email address.";
  }
  return null;
}

/**
 * How many times the password appears in known breaches (Have I Been Pwned, k-anonymity): only
 * the first 5 hex characters of its SHA-1 leave the server, and padding hides the answer's size.
 * Returns null if the service cannot be reached, so an outage does not block sign-up.
 */
export async function breachCount(password: string, fetcher: typeof fetch = fetch): Promise<number | null> {
  const sha1 = createHash("sha1").update(password).digest("hex").toUpperCase();
  const prefix = sha1.slice(0, 5);
  const suffix = sha1.slice(5);
  try {
    const res = await fetcher(`https://api.pwnedpasswords.com/range/${prefix}`, {
      headers: { "Add-Padding": "true", "User-Agent": "remwa-avatars-auth" },
      signal: AbortSignal.timeout(2500),
      cache: "no-store",
    });
    if (!res.ok) return null;
    for (const line of (await res.text()).split("\n")) {
      const [hash, count] = line.trim().split(":");
      if (hash === suffix) return Number(count) || 0;
    }
    return 0;
  } catch {
    return null;
  }
}

/**
 * Where to go after signing in. Only a path on this site: no scheme, no host, no `//` or `/\`
 * (both read as another host), no control characters. Anything else goes to the dashboard.
 */
export function safeNext(raw: unknown, fallback = "/dashboard"): string {
  if (typeof raw !== "string" || raw.length === 0 || raw.length > 512) return fallback;
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return fallback;
  if (/[\u0000-\u001f\u007f\\]/.test(raw)) return fallback;
  try {
    const url = new URL(raw, "https://placeholder.invalid");
    if (url.origin !== "https://placeholder.invalid") return fallback;
    return url.pathname + url.search + url.hash;
  } catch {
    return fallback;
  }
}

export const OAUTH_PROVIDERS = ["google", "github"] as const;
export type OAuthProvider = (typeof OAUTH_PROVIDERS)[number];

/**
 * The providers switched on in this deployment (`AUTH_OAUTH_PROVIDERS=google,github`), so a button
 * only shows once the provider is set up in Supabase and would not fail.
 */
export function enabledProviders(setting = process.env.AUTH_OAUTH_PROVIDERS ?? ""): OAuthProvider[] {
  const on = new Set(setting.split(",").map((p) => p.trim().toLowerCase()));
  return OAUTH_PROVIDERS.filter((p) => on.has(p));
}

/** A rate-limit bucket: an HMAC, so the database never holds an IP address or email. */
export function rateBucket(secret: string, kind: string, value: string): string {
  const key = createHmac("sha256", secret).update("auth-rate-v1").digest();
  return createHmac("sha256", key).update(`${kind}:${value.toLowerCase()}`).digest("hex");
}

/** Six-digit authenticator codes only, spaces allowed as typed from the app. */
export const TotpCode = z.string().transform((c) => c.replace(/\s+/g, "")).pipe(
  z.string().regex(/^\d{6}$/, "Enter the 6-digit code from your authenticator app."),
);

/** Organisation roles that must use a second factor (Aaron, 2026-11-20). */
export const MFA_REQUIRED_ROLES = ["owner", "admin"] as const;
export const mfaRequiredFor = (role: string | null | undefined) =>
  !!role && (MFA_REQUIRED_ROLES as readonly string[]).includes(role);

/**
 * What the pages know about the visitor (FR-AUTH-01): `unknown` when the session could not be
 * checked (Supabase down or slow), so nothing is guessed. Each signed-in state names the one page
 * that finishes it, and `acct` is an opaque tag for the account, so open tabs and other pages can
 * tell when a different account has signed in without ever seeing who it is.
 */
export type SessionView =
  | { state: "signed_out" | "unknown" }
  | { state: "signed_in" | "mfa" | "setup"; href: string; label: string; acct: string };

export function sessionView(s: { user: boolean; acct?: string; mfaPending?: boolean; member?: boolean } | null): SessionView {
  if (!s) return { state: "unknown" };
  if (!s.user || !s.acct) return { state: "signed_out" };
  if (s.mfaPending) return { state: "mfa", href: "/login/mfa", label: "Finish signing in", acct: s.acct };
  if (!s.member) return { state: "setup", href: "/welcome", label: "Finish setup", acct: s.acct };
  return { state: "signed_in", href: "/dashboard", label: "Dashboard", acct: s.acct };
}

/** The opaque account tag: an HMAC of the user id, so it cannot be traced back to the user. */
export function accountTag(secret: string, userId: string): string {
  const key = createHmac("sha256", secret).update("session-acct-v1").digest();
  return createHmac("sha256", key).update(userId).digest("hex").slice(0, 32);
}

/** True if the request carries a Supabase session cookie (`sb-<ref>-auth-token`, maybe chunked). */
export const hasSessionCookie = (names: string[]) => names.some((n) => /^sb-[^-]+-auth-token(\.\d+)?$/.test(n));

/** An auth error that means "could not check", not "not signed in": network, timeout or 5xx. */
export const unreachable = (e: { status?: number; name?: string } | null | undefined) =>
  !!e && (e.name === "AuthRetryableFetchError" || !e.status || e.status >= 500);
