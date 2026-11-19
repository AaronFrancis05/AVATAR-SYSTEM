"use server";

import { headers } from "next/headers";
import { z } from "zod";
import { userClient } from "@/server/session";

export type LinkState = { sent?: string; error?: string };

/**
 * Emails a one-time sign-in link (FR-AUTH-01). Opening it proves the address, so there is no
 * separate verification step; a new address becomes a new user.
 */
export async function sendSignInLink(_: LinkState, form: FormData): Promise<LinkState> {
  const email = z.email().safeParse(String(form.get("email") ?? "").trim().toLowerCase());
  if (!email.success) return { error: "Enter a valid email address." };
  const h = await headers();
  const origin = h.get("origin") ?? `${h.get("x-forwarded-proto") ?? "https"}://${h.get("host")}`;
  const supabase = await userClient();
  const { error } = await supabase.auth.signInWithOtp({
    email: email.data,
    options: { emailRedirectTo: `${origin}/auth/callback`, shouldCreateUser: true },
  });
  if (error) {
    const wait = /rate limit|seconds/i.test(error.message);
    return { error: wait ? "Too many links sent. Wait a minute and try again." : "The link could not be sent. Try again." };
  }
  return { sent: email.data };
}
