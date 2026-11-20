"use server";

import { revalidatePath } from "next/cache";
import { clientIp, LIMITS, overLimit } from "@/server/auth-guard";
import { mfaRequiredFor, TotpCode } from "@/server/auth-policy";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";

// Authenticator-app MFA (FR-AUTH-01; owners and admins must have one, Aaron 2026-11-20).

export type Started = { factorId?: string; qr?: string; secret?: string; error?: string };
export type ConfirmState = { error?: string; done?: boolean };

export async function startEnroll(): Promise<Started> {
  const { user } = await requireUser({ mfaSetup: true });
  // A setup that was started and never finished leaves an unverified factor; clear it first.
  const { data: list } = await user.auth.mfa.listFactors();
  for (const f of list?.all ?? []) {
    if (f.status === "unverified") await user.auth.mfa.unenroll({ factorId: f.id });
  }
  if (list?.totp.some((f) => f.status === "verified")) return { error: "An authenticator app is already set up." };
  const { data, error } = await user.auth.mfa.enroll({ factorType: "totp", friendlyName: "Authenticator app", issuer: "Remwa Avatars" });
  if (error || !data) return { error: "Setup could not start. Try again." };
  return { factorId: data.id, qr: data.totp.qr_code, secret: data.totp.secret };
}

/** The factor ID comes from the form, but Supabase only acts on the signed-in user's own factors. */
export async function confirmEnroll(_: ConfirmState, form: FormData): Promise<ConfirmState> {
  const { user, who } = await requireUser({ mfaSetup: true });
  const code = TotpCode.safeParse(String(form.get("code") ?? ""));
  if (!code.success) return { error: code.error.issues[0]?.message };
  if (await overLimit(...LIMITS.mfa(await clientIp(), who.id))) return { error: "Too many attempts. Wait 15 minutes." };
  const factorId = String(form.get("factorId") ?? "");
  if (!factorId) return { error: "Start the setup again." };
  const { error } = await user.auth.mfa.challengeAndVerify({ factorId, code: code.data });
  if (error) return { error: "That code did not work. Check the time on your phone is set automatically, then try the current code." };
  revalidatePath("/dashboard/security");
  return { done: true };
}

export async function removeFactor(form: FormData): Promise<void> {
  const { user, who, mfa } = await requireUser({ mfaSetup: true });
  const m = await membership(user, who.id);
  // Owners and admins keep theirs; Supabase also refuses this without a verified second factor.
  if (mfaRequiredFor(m?.role) || mfa.current !== "aal2") return;
  await user.auth.mfa.unenroll({ factorId: String(form.get("factorId")) });
  await user.auth.refreshSession();
  revalidatePath("/dashboard/security");
}
