"use server";

import { revalidatePath } from "next/cache";
import { dismiss, isPlatformAdmin, takedown } from "@/server/abuse";
import { ApiError } from "@/server/http";
import { requireUser } from "@/server/session";

export type DecideState = { error?: string; done?: string };

/** Take down or dismiss one report (FR-SAF-05). Platform owners and admins only. */
export async function decideAction(_: DecideState, form: FormData): Promise<DecideState> {
  try {
    const { who } = await requireUser();
    if (!(await isPlatformAdmin(who.id))) return { error: "Only platform admins handle reports." };
    const id = String(form.get("id") ?? "");
    const note = String(form.get("note") ?? "").trim();
    let done: string;
    if (form.get("intent") === "takedown") {
      const r = await takedown(id, who.id, note);
      done = `Taken down: ${r.persona_disabled ? "persona disabled, " : ""}${r.sessions_ended} live call(s) ended, `
        + `${r.videos_withdrawn} video(s) withdrawn.`;
    } else {
      await dismiss(id, who.id, note);
      done = "Dismissed.";
    }
    revalidatePath("/dashboard/reports");
    return { done };
  } catch (e) {
    if (e instanceof ApiError && e.status < 500) return { error: e.message };
    console.error("abuse decision failed", e);
    return { error: "Something went wrong. Try again." };
  }
}
