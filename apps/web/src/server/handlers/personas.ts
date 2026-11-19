import { authenticate } from "../auth";
import { db, must } from "../db";
import { handle, idParam, json, readBody, readQuery } from "../http";
import { page } from "../list";
import { ListQuery, PersonaCreate, PersonaUpdate } from "../schemas";

// Personas (FR-PER-01). The database checks that the avatar and voice are ready and belong to
// the organisation or the stock library, with usable consent (check_persona_assets); a
// violation comes back as 422 rule_violated. Personas are disabled, not deleted, because
// sessions keep pointing at them.

const COLUMNS = "id, name, avatar_id, voice_id, language, llm, system_prompt, greeting, status, created_at, updated_at";

export const createPersona = handle(async (req) => {
  const caller = await authenticate(req);
  const body = await readBody(req, PersonaCreate);
  const row = must(await db().from("personas").insert({ ...body, org_id: caller.orgId }).select(COLUMNS).single());
  return json(row, 201);
});

export const listPersonas = handle(async (req) => {
  const caller = await authenticate(req);
  const q = readQuery(req, ListQuery);
  return page(db().from("personas").select(COLUMNS).eq("org_id", caller.orgId), q, "Personas");
});

export const getPersona = handle<{ id: string }>(async (req, ctx) => {
  const caller = await authenticate(req);
  const id = await idParam(ctx, "Persona");
  return json(must(await db().from("personas").select(COLUMNS).eq("id", id).eq("org_id", caller.orgId).maybeSingle(),
    "Persona"));
});

export const updatePersona = handle<{ id: string }>(async (req, ctx) => {
  const caller = await authenticate(req);
  const id = await idParam(ctx, "Persona");
  const body = await readBody(req, PersonaUpdate);
  return json(must(await db().from("personas").update({ ...body, updated_at: new Date().toISOString() })
    .eq("id", id).eq("org_id", caller.orgId).select(COLUMNS).maybeSingle(), "Persona"));
});
