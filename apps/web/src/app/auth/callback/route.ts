import type { EmailOtpType } from "@supabase/supabase-js";
import { type NextRequest, NextResponse } from "next/server";
import { safeNext } from "@/server/auth-policy";
import { mfaState, userClient } from "@/server/session";

const OTP_TYPES = new Set<EmailOtpType>(["signup", "magiclink", "recovery", "email_change", "email", "invite"]);

// Where emailed links (sign-up confirmation, sign-in link, password reset) and Google or GitHub
// land. Trades the one-time code for a session cookie; `next` may only be a path on this site.
export async function GET(request: NextRequest) {
  const url = new URL(request.url);
  const next = safeNext(url.searchParams.get("next"));
  const go = (path: string) => {
    const res = NextResponse.redirect(new URL(path, url.origin));
    res.headers.set("Cache-Control", "no-store");
    res.headers.set("Referrer-Policy", "no-referrer"); // keep the code out of any Referer
    return res;
  };
  if (url.searchParams.get("error")) return go("/login?error=provider");

  const supabase = await userClient();
  const code = url.searchParams.get("code");
  const tokenHash = url.searchParams.get("token_hash");
  const type = url.searchParams.get("type") as EmailOtpType | null;
  let ok = false;
  if (code) {
    ok = !(await supabase.auth.exchangeCodeForSession(code)).error;
  } else if (tokenHash && type && OTP_TYPES.has(type)) {
    ok = !(await supabase.auth.verifyOtp({ token_hash: tokenHash, type })).error;
  }
  if (!ok) return go(next === "/reset-password" ? "/forgot-password?error=link" : "/login?error=link");

  const mfa = await mfaState(supabase);
  if (mfa.hasFactor && mfa.current !== "aal2") return go(`/login/mfa?next=${encodeURIComponent(next)}`);
  return go(next);
}
