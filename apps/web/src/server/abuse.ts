import { z } from "zod";
import { db, dbError } from "./db";
import { ApiError } from "./http";
import { closeRoom } from "./livekit";

// Abuse reports and takedown (FR-SAF-05). The public form saves a report; the database links it to
// what it names, writes the audit log and emails the alert address (20261126170000_abuse_reports.sql).
// Platform admins take content down or dismiss the report from /dashboard/reports.

export const ABUSE_CATEGORIES = {
  sexual: "Sexual content",
  minors: "Harm to children",
  hate: "Hate or harassment",
  fraud: "Scam or fraud",
  impersonation: "Pretends to be a real person or organisation",
  election_misinformation: "False election information",
  likeness_without_consent: "Uses my face or voice without my consent",
  other: "Something else",
} as const;

export const TARGET_TYPES = { persona: "An avatar or assistant", video: "A video", session: "A live call", other: "Not sure" } as const;

export const AbuseReportInput = z.object({
  target_type: z.enum(Object.keys(TARGET_TYPES) as [keyof typeof TARGET_TYPES]),
  target_ref: z.string().trim().min(1, "Say where you saw it: a link, an ID or the website").max(500),
  category: z.enum(Object.keys(ABUSE_CATEGORIES) as [keyof typeof ABUSE_CATEGORIES]),
  description: z.string().trim().min(10, "Describe what happened in a sentence or two").max(4000),
  reporter_email: z.union([z.literal(""), z.email("Check the email address").max(320)]).transform((v) => v || null),
});

export async function submitReport(input: z.infer<typeof AbuseReportInput>): Promise<string> {
  const { data, error } = await db().from("abuse_reports").insert(input).select("id").single();
  if (error) throw dbError(error);
  return data.id as string;
}

/** True for owners and admins of the platform's own organisation: the only people who see reports. */
export async function isPlatformAdmin(userId: string): Promise<boolean> {
  const { data, error } = await db().from("members").select("role, organisations!inner(is_platform)")
    .eq("user_id", userId).eq("organisations.is_platform", true).in("role", ["owner", "admin"]).limit(1);
  if (error) throw dbError(error);
  return (data ?? []).length > 0;
}

export type ReportRow = {
  id: string; target_type: string; target_ref: string; category: keyof typeof ABUSE_CATEGORIES; description: string;
  reporter_email: string | null; persona_id: string | null; video_job_id: string | null; session_id: string | null;
  status: string; due_at: string; handled_at: string | null; resolution: string | null; created_at: string;
  personas: { name: string; status: string } | null;
};

export async function listReports(open: boolean): Promise<ReportRow[]> {
  let q = db().from("abuse_reports").select("id, target_type, target_ref, category, description, reporter_email, persona_id, "
    + "video_job_id, session_id, status, due_at, handled_at, resolution, created_at, personas(name, status)");
  q = open ? q.in("status", ["new", "reviewing"]).order("due_at") : q.in("status", ["actioned", "dismissed"])
    .order("handled_at", { ascending: false }).limit(20);
  const { data, error } = await q;
  if (error) throw dbError(error);
  return (data ?? []) as unknown as ReportRow[];
}

export type TakedownResult = { rooms: string[]; files: string[]; persona_disabled: boolean; sessions_ended: number; videos_withdrawn: number };

/** Disables the persona, ends its calls, withdraws its videos, then closes the rooms and deletes the files. */
export async function takedown(reportId: string, userId: string, note: string): Promise<TakedownResult> {
  const { data, error } = await db().rpc("abuse_takedown", { report_in: reportId, actor_in: userId, note_in: note });
  if (error) throw error.code === "23514" || error.code === "P0002" ? new ApiError(422, "rule_violated", error.message) : dbError(error);
  const result = data as TakedownResult;
  await Promise.all(result.rooms.map((room) => closeRoom(room)));
  const paths = result.files.flatMap((ref) => {
    const path = ref.replace(/^videos\//, "");
    return [path, path.replace(/\.mp4$/, ".vtt")];
  });
  if (paths.length) {
    const removed = await db().storage.from("videos").remove(paths);
    if (removed.error) console.error("takedown: video files not deleted", removed.error.message);
  }
  return result;
}

export async function dismiss(reportId: string, userId: string, note: string): Promise<void> {
  const { error } = await db().rpc("abuse_dismiss", { report_in: reportId, actor_in: userId, note_in: note });
  if (error) throw error.code === "23514" || error.code === "P0002" ? new ApiError(422, "rule_violated", error.message) : dbError(error);
}
