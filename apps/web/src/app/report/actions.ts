"use server";

import { z } from "zod";
import { AbuseReportInput, submitReport } from "@/server/abuse";
import { clientIp, overLimit } from "@/server/auth-guard";

export type ReportState = { error?: string; done?: boolean };

/** Public abuse report (FR-SAF-05). No account needed; limited per IP; bots fill the hidden field. */
export async function reportAction(_: ReportState, form: FormData): Promise<ReportState> {
  if (String(form.get("website") ?? "") !== "") return { done: true }; // the hidden field: quietly drop it
  try {
    const input = AbuseReportInput.parse({
      target_type: form.get("target_type"), target_ref: form.get("target_ref") ?? "", category: form.get("category"),
      description: form.get("description") ?? "", reporter_email: String(form.get("reporter_email") ?? "").trim(),
    });
    if (await overLimit({ kind: "report-ip", value: await clientIp(), max: 5, windowS: 3600 })) {
      return { error: "Too many reports from this connection. Try again in an hour." };
    }
    await submitReport(input);
    return { done: true };
  } catch (e) {
    if (e instanceof z.ZodError) return { error: e.issues[0]?.message ?? "Check the form" };
    console.error("abuse report failed", e);
    return { error: "The report could not be sent. Try again in a minute." };
  }
}
