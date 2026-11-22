"use server";

import { redirect } from "next/navigation";
import { z } from "zod";
import { ApiError } from "@/server/http";
import { createOrganisation, OrgName } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import { Onboarding } from "@/server/workspace";

export type WelcomeState = { error?: string };

const Country = z.string().regex(/^[A-Z]{2}$/);

/**
 * The welcome flow's last step (UC-01). Creates the organisation (the user becomes its owner),
 * sets its country, and keeps the answers that shape starter templates in the user's own profile.
 */
export async function finishWelcome(_: WelcomeState, form: FormData): Promise<WelcomeState> {
  const { user, who } = await requireUser();
  const name = OrgName.safeParse(form.get("org_name"));
  if (!name.success) return { error: name.error.issues[0]?.message ?? "Enter your organisation's name." };
  const answers = Onboarding.safeParse({
    use_cases: form.getAll("use_cases"),
    languages: form.getAll("languages"),
    team_size: form.get("team_size"),
    starter_avatar: form.get("starter_avatar") || null,
  });
  if (!answers.success) return { error: answers.error.issues[0]?.message ?? "Check your answers." };
  let orgId: string;
  try {
    orgId = (await createOrganisation(user, who, name.data)).orgId;
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) redirect("/dashboard");
    if (e instanceof ApiError) return { error: e.message };
    throw e;
  }
  const country = Country.safeParse(form.get("country"));
  if (country.success) {
    await user.from("organisations").update({ country: country.data }).eq("id", orgId);
  }
  await user.auth.updateUser({ data: { onboarding: answers.data } });
  const params = new URLSearchParams({ language: answers.data.languages[0] });
  if (answers.data.starter_avatar) params.set("avatar", answers.data.starter_avatar);
  // The new owner must set up an authenticator app before any other page (requireUser, Aaron
  // 2026-11-20), so go there first and on to the setup wizard after. Sending them to the wizard
  // directly chained two redirects and left a blank page.
  const next = `/dashboard/setup?${params}`;
  redirect(`/dashboard/security?${new URLSearchParams({ required: "1", next })}`);
}
