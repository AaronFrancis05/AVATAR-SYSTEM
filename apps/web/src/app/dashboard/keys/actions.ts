"use server";

import { revalidatePath } from "next/cache";
import { z } from "zod";
import { createKey, createOrganisation, membership, revokeKey, rotateKey } from "@/server/dashboard";
import { ApiError } from "@/server/http";
import { requireUser } from "@/server/session";

export type FormState = { error?: string; key?: string; prefix?: string; done?: string };

// The organisation always comes from the user's own membership, never from the form, so a
// tampered form cannot act on another organisation.

function message(e: unknown): string {
  if (e instanceof ApiError && e.status < 500) return e.message;
  if (e instanceof z.ZodError) return e.issues[0]?.message ?? "Check the form";
  console.error("dashboard action failed", e);
  return "Something went wrong. Try again.";
}

export async function createOrganisationAction(_: FormState, form: FormData): Promise<FormState> {
  try {
    const { user, who } = await requireUser();
    await createOrganisation(user, who, String(form.get("name") ?? ""));
  } catch (e) {
    return { error: message(e) };
  }
  revalidatePath("/dashboard/keys");
  return { done: "Organisation created" };
}

async function ownOrg() {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  if (!m) throw new ApiError(404, "not_found", "Create your organisation first");
  return { user, who, orgId: m.orgId };
}

export async function createKeyAction(_: FormState, form: FormData): Promise<FormState> {
  try {
    const { user, who, orgId } = await ownOrg();
    const mode = form.get("mode") === "live" ? "live" : "test";
    const issued = await createKey(user, who, orgId, mode, String(form.get("name") ?? ""));
    revalidatePath("/dashboard/keys");
    return { key: issued.key, prefix: issued.prefix };
  } catch (e) {
    return { error: message(e) };
  }
}

export async function rotateKeyAction(_: FormState, form: FormData): Promise<FormState> {
  try {
    const { user, who, orgId } = await ownOrg();
    const issued = await rotateKey(user, who, orgId, String(form.get("id") ?? ""));
    revalidatePath("/dashboard/keys");
    return { key: issued.key, prefix: issued.prefix };
  } catch (e) {
    return { error: message(e) };
  }
}

export async function revokeKeyAction(_: FormState, form: FormData): Promise<FormState> {
  try {
    const { user, who, orgId } = await ownOrg();
    await revokeKey(user, who, orgId, String(form.get("id") ?? ""));
    revalidatePath("/dashboard/keys");
    return { done: "Key revoked" };
  } catch (e) {
    return { error: message(e) };
  }
}
