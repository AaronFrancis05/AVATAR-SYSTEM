import { must } from "./db";
import { json } from "./http";
import type { ListQuery } from "./schemas";
import type { z } from "zod";

// A Supabase select builder, already filtered to the caller's organisation. Its generic types
// depend on the generated database types, which this project does not use.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Select = any;

/** Newest first, `limit` per page, `before` as the cursor. */
export async function page(select: Select, q: z.infer<typeof ListQuery>, what: string): Promise<Response> {
  let query = select;
  if (q.before) query = query.lt("created_at", q.before);
  const rows = must<unknown[]>(await query.order("created_at", { ascending: false }).limit(q.limit + 1), what);
  return json({ data: rows.slice(0, q.limit), has_more: rows.length > q.limit });
}
