"use server";

import { redirect } from "next/navigation";
import { z } from "zod";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";

export type SetupState = { error?: string };

const Persona = z.object({
  persona: z.string().uuid().optional(),
  name: z.string().trim().min(1, "Give the avatar a name").max(200),
  avatar_id: z.string().uuid("Pick an avatar"),
  voice_id: z.string().uuid("Pick a voice"),
  language: z.enum(["lg", "sw", "en"]),
  system_prompt: z.string().trim().max(20_000, "Keep the instructions under 20,000 characters"),
  greeting: z.string().trim().max(2_000, "Keep the greeting under 2,000 characters"),
});

/**
 * Saves the wizard's persona (FR-PER-01) through the user's own session: row-level security
 * allows writers only, and check_persona_assets refuses avatars or voices that are not ready.
 */
export async function savePersona(_: SetupState, form: FormData): Promise<SetupState> {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  if (!m) redirect("/welcome");
  const p = Persona.safeParse({
    persona: form.get("persona") || undefined,
    name: form.get("name"), avatar_id: form.get("avatar_id"), voice_id: form.get("voice_id"),
    language: form.get("language"), system_prompt: form.get("system_prompt") ?? "", greeting: form.get("greeting") ?? "",
  });
  if (!p.success) return { error: p.error.issues[0]?.message ?? "Check the form." };
  const { persona, ...fields } = p.data;
  const q = persona
    ? user.from("personas").update({ ...fields, updated_at: new Date().toISOString() }).eq("id", persona).eq("org_id", m.orgId)
    : user.from("personas").insert({ ...fields, org_id: m.orgId });
  const { data, error } = await q.select("id").maybeSingle();
  if (error) {
    if (error.code === "23514") return { error: "That avatar or voice is not ready yet. Pick another." };
    if (error.code === "42501") return { error: "Your role cannot create avatars. Ask an owner or admin." };
    return { error: "The avatar could not be saved. Try again." };
  }
  if (!data) return { error: "That avatar no longer exists." };
  redirect(`/dashboard/setup?persona=${data.id}&step=4`);
}
