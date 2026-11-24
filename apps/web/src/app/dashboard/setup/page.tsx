import { redirect } from "next/navigation";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import { catalog, LANGUAGES, personas, portrait } from "@/server/workspace";
import { SetupWizard } from "./setup-wizard";

export const metadata = { title: "Set up an avatar" };
export const dynamic = "force-dynamic";

type Search = { job?: string; avatar?: string; language?: string; persona?: string; step?: string; mode?: string };

// First avatar setup (onboarding C): avatar, voice and language, instructions, test, share.
// Steps 1 to 3 save a persona; steps 4 and 5 work on the saved one.
export default async function SetupPage({ searchParams }: { searchParams: Promise<Search> }) {
  const q = await searchParams;
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  if (!m) redirect("/welcome");
  const [{ avatars, voices }, mine] = await Promise.all([catalog(m.orgId), personas(user, m.orgId)]);
  const existing = q.persona ? mine.find((p) => p.id === q.persona) ?? null : null;
  const lang = (LANGUAGES.find((l) => l.code === (existing?.language ?? q.language))?.code ?? "en");
  const job = (q.job ?? "").slice(0, 2000);
  return (
    <SetupWizard
      key={`${existing?.id ?? "new"}-${q.step ?? ""}`}
      avatars={avatars.map((a) => ({ id: a.id, name: a.name, ready: a.status === "ready", portrait: portrait(a), spec: a.spec }))}
      voices={voices.map((v) => ({ id: v.id, name: v.name, language: v.language }))}
      initial={{
        persona: existing?.id ?? null,
        name: existing?.name ?? "",
        avatar_id: existing?.avatar_id ?? q.avatar ?? avatars.find((a) => a.status === "ready")?.id ?? "",
        voice_id: existing?.voice_id ?? (voices.find((v) => v.language === lang) ?? voices[0])?.id ?? "",
        language: lang,
        system_prompt: existing?.system_prompt ?? job,
        greeting: existing?.greeting ?? LANGUAGES.find((l) => l.code === lang)!.hello,
        mode: q.mode === "video" ? "video" : "live",
      }}
      startStep={existing && q.step === "4" ? 3 : existing && q.step === "5" ? 4 : 0}
    />
  );
}
