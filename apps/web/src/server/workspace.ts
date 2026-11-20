import { z } from "zod";
import type { UserDb } from "./dashboard";
import { db, dbError, platformOrgId } from "./db";

// Read models for the dashboard workspace, onboarding and the avatar library (FR-PER-01,
// FR-AVT-01). Catalog reads mirror /api/v1/avatars and /api/v1/voices: the organisation's own
// rows plus the stock library. Unlike the API, avatars still being prepared are listed too, so
// the library can say "getting ready" instead of hiding them; personas can only use ready ones
// (check_persona_assets enforces it in the database).

export interface CatalogAvatar { id: string; name: string; type: string; status: string; spec: string | null }
export interface CatalogVoice { id: string; name: string; language: string; status: string }
export interface PersonaRow {
  id: string; name: string; avatar_id: string; voice_id: string; language: string;
  system_prompt: string; greeting: string; status: string; created_at: string;
}
export interface SessionRow {
  id: string; persona_id: string; mode: string; state: string; started_at: string | null;
  active_seconds: number; created_at: string;
}

/** Portrait in apps/web/public/avatars, published by tools/design/publish_landing_v5.py. */
export const portrait = (a: Pick<CatalogAvatar, "spec">) => (a.spec ? `/avatars/${a.spec}.webp` : null);

export const LANGUAGES = [
  { code: "lg", name: "Luganda", hello: "Oli otya? Nkuyambe ntya leero?" },
  { code: "sw", name: "Swahili", hello: "Karibu! Nikusaidie vipi leo?" },
  { code: "en", name: "English", hello: "Hello, how can I help you today?" },
] as const;

export const USE_CASES = [
  { key: "education", name: "Education and training", examples: "Lessons, revision, staff induction", prop: "notebook" },
  { key: "health", name: "Health and public info", examples: "Clinic front desk, campaigns, notices", prop: "heart" },
  { key: "media", name: "Media and marketing", examples: "Presenters, ads, product videos", prop: "megaphone" },
  { key: "service", name: "Customer service", examples: "Banks, telecoms, shops, help desks", prop: "bag" },
] as const;

/** What the welcome flow keeps in the user's own profile (auth user_metadata), not in a table. */
export const Onboarding = z.object({
  use_cases: z.array(z.enum(["education", "health", "media", "service"])).max(4),
  languages: z.array(z.enum(["lg", "sw", "en"])).min(1, "Pick at least one language").max(3),
  team_size: z.enum(["1", "2-10", "11-50", "50+"]),
  starter_avatar: z.string().uuid().nullable(),
});
export type Onboarding = z.infer<typeof Onboarding>;

export async function catalog(orgId: string): Promise<{ avatars: CatalogAvatar[]; voices: CatalogVoice[] }> {
  const platform = await platformOrgId();
  const visible = `org_id.eq.${orgId},org_id.eq.${platform}`;
  const [a, v] = await Promise.all([
    db().from("avatars").select("id, name, type, status, assets").or(visible).neq("status", "failed").order("name"),
    db().from("voices").select("id, name, language, status").or(visible).eq("status", "ready").order("name"),
  ]);
  if (a.error) throw dbError(a.error);
  if (v.error) throw dbError(v.error);
  return {
    avatars: (a.data ?? []).map((r) => ({
      id: r.id as string, name: r.name as string, type: r.type as string, status: r.status as string,
      spec: ((r.assets as { spec?: string } | null)?.spec ?? null),
    })),
    voices: (v.data ?? []) as CatalogVoice[],
  };
}

/** Through the user's own session, so row-level security decides what they see. */
export async function personas(user: UserDb, orgId: string): Promise<PersonaRow[]> {
  const { data, error } = await user.from("personas")
    .select("id, name, avatar_id, voice_id, language, system_prompt, greeting, status, created_at")
    .eq("org_id", orgId).order("created_at", { ascending: false });
  if (error) throw dbError(error);
  return (data ?? []) as PersonaRow[];
}

export async function recentSessions(user: UserDb, orgId: string, limit = 6): Promise<SessionRow[]> {
  const { data, error } = await user.from("sessions")
    .select("id, persona_id, mode, state, started_at, active_seconds, created_at")
    .eq("org_id", orgId).order("created_at", { ascending: false }).limit(limit);
  if (error) throw dbError(error);
  return (data ?? []).map((r) => ({ ...r, active_seconds: Number(r.active_seconds) })) as SessionRow[];
}

/** Live minutes used this calendar month (UTC), from sessions' active time. */
export async function liveMinutesThisMonth(user: UserDb, orgId: string): Promise<number> {
  const start = new Date();
  start.setUTCDate(1);
  start.setUTCHours(0, 0, 0, 0);
  const { data, error } = await user.from("sessions").select("active_seconds")
    .eq("org_id", orgId).gte("created_at", start.toISOString());
  if (error) throw dbError(error);
  return Math.ceil((data ?? []).reduce((s, r) => s + Number(r.active_seconds), 0) / 60);
}
