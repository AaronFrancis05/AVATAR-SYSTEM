"use server";

import { clientIp, overLimit } from "@/server/auth-guard";
import { type Certificate, revokeWithCode } from "@/server/revocation";

export type RevokeState = { error?: string; certificates?: Certificate[] };

/** A person withdraws consent for their face and voice (FR-CNS-04). No account: the code is the proof. */
export async function revokeAction(_: RevokeState, form: FormData): Promise<RevokeState> {
  const code = String(form.get("code") ?? "").trim();
  if (code.length < 8 || code.length > 200) return { error: "Enter the revocation code from your consent link or card." };
  // Per IP, so codes cannot be guessed at speed; a real person needs one try.
  if (await overLimit({ kind: "revoke-ip", value: await clientIp(), max: 10, windowS: 3600 })) {
    return { error: "Too many tries from this connection. Try again in an hour." };
  }
  try {
    const certificates = await revokeWithCode(code);
    if (!certificates) return { error: "That code was not recognised. Check it and try again, or contact us." };
    return { certificates };
  } catch (e) {
    console.error("revocation failed", e);
    return { error: "Something went wrong. Try again in a minute." };
  }
}
