import { type NextRequest, NextResponse } from "next/server";
import { userClient } from "@/server/session";

// Where the emailed sign-in link lands: trades the one-time code for a session cookie.
export async function GET(request: NextRequest) {
  const url = new URL(request.url);
  const code = url.searchParams.get("code");
  if (code) {
    const supabase = await userClient();
    const { error } = await supabase.auth.exchangeCodeForSession(code);
    if (!error) return NextResponse.redirect(new URL("/dashboard/keys", url.origin));
  }
  return NextResponse.redirect(new URL("/login?error=link", url.origin));
}
