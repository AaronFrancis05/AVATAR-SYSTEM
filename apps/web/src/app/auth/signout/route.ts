import { type NextRequest, NextResponse } from "next/server";
import { userClient } from "@/server/session";

// Sign-out is a POST from our own pages only: a cross-site form cannot sign someone out.
export async function POST(request: NextRequest) {
  const site = request.headers.get("sec-fetch-site");
  const origin = request.headers.get("origin");
  if ((site && site !== "same-origin") || (origin && origin !== new URL(request.url).origin)) {
    return new NextResponse("Cross-site request refused", { status: 403 });
  }
  const supabase = await userClient();
  const everywhere = (await request.formData().catch(() => null))?.get("scope") === "global";
  await supabase.auth.signOut({ scope: everywhere ? "global" : "local" });
  const res = NextResponse.redirect(new URL("/login?signed_out=1", request.url), { status: 303 });
  res.headers.set("Clear-Site-Data", '"cache"');
  return res;
}
