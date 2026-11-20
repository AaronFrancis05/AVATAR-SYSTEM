import { headers } from "next/headers";
import { rateBucket } from "./auth-policy";
import { db } from "./db";
import { env } from "./env";

// Request-side checks for the sign-in screens (FR-AUTH-01, NFR-SEC).

/** The caller's IP. On Vercel the first x-forwarded-for entry is set by Vercel, not the client. */
export async function clientIp(): Promise<string> {
  const h = await headers();
  return h.get("x-real-ip") ?? h.get("x-forwarded-for")?.split(",")[0]?.trim() ?? "unknown";
}

/**
 * The site's own origin for links in emails and OAuth returns. SITE_URL when set; otherwise the
 * request's host. Supabase only follows return URLs on its allow list, so a forged Host header
 * cannot send a sign-in link to another site.
 */
export async function siteOrigin(): Promise<string> {
  if (process.env.SITE_URL) return new URL(process.env.SITE_URL).origin;
  const h = await headers();
  const host = h.get("x-forwarded-host") ?? h.get("host");
  const proto = h.get("x-forwarded-proto") ?? (host?.startsWith("localhost") ? "http" : "https");
  return `${proto}://${host}`;
}

export type Limit = { kind: string; value: string; max: number; windowS: number };

/**
 * Counts this attempt against each limit; true if any is over. Fails open (and logs) if the
 * counter cannot be reached, because Supabase's own per-IP limits still stand behind it.
 */
export async function overLimit(...limits: Limit[]): Promise<boolean> {
  const results = await Promise.all(limits.map(async ({ kind, value, max, windowS }) => {
    const { data, error } = await db().rpc("auth_rate_hit", {
      bucket_in: rateBucket(env.supabaseSecretKey, kind, value),
      window_s: windowS,
    });
    if (error) {
      console.error("auth rate limit unavailable", error.code);
      return false;
    }
    return Number(data) > max;
  }));
  return results.some(Boolean);
}

/** Per-IP and per-account limits for each screen, per 15 minutes unless noted. */
export const LIMITS = {
  signIn: (ip: string, email: string): Limit[] => [
    { kind: "signin-ip", value: ip, max: 30, windowS: 900 },
    { kind: "signin-email", value: email, max: 8, windowS: 900 },
  ],
  emailSend: (ip: string, email: string): Limit[] => [
    { kind: "mail-ip", value: ip, max: 10, windowS: 900 },
    { kind: "mail-email", value: email, max: 3, windowS: 900 },
  ],
  mfa: (ip: string, userId: string): Limit[] => [
    { kind: "mfa-ip", value: ip, max: 30, windowS: 900 },
    { kind: "mfa-user", value: userId, max: 8, windowS: 900 },
  ],
} as const;
