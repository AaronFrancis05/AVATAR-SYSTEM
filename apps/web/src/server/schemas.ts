import { extendZodWithOpenApi } from "@asteasolutions/zod-to-openapi";
import { z } from "zod";

// Request and response shapes for REST v1. The handlers parse with these and openapi.ts
// documents them, so the docs cannot drift from what the API accepts.
extendZodWithOpenApi(z);

const Id = z.uuid();
const Timestamp = z.string().openapi({ format: "date-time" });
const Language = z.string().regex(/^[a-z]{2,3}$/).openapi({ description: "ISO 639 code, e.g. en, lg, sw", example: "en" });

export const ErrorBody = z.object({
  error: z.object({ code: z.string(), message: z.string(), details: z.unknown().optional() }),
}).openapi("Error");

export const ListQuery = z.object({
  limit: z.coerce.number().int().min(1).max(100).default(20),
  before: z.iso.datetime({ offset: true }).optional()
    .openapi({ description: "Return items created before this time (the last item's created_at)" }),
});

export const listOf = <T extends z.ZodType>(item: T) => z.object({ data: z.array(item), has_more: z.boolean() });

// ---------------------------------------------------------------- catalogue

export const Avatar = z.object({
  id: Id, name: z.string(), type: z.enum(["stock", "photo", "video_twin", "3d"]),
  status: z.enum(["pending", "processing", "ready", "failed", "disabled"]), created_at: Timestamp,
}).openapi("Avatar");

export const Voice = z.object({
  id: Id, name: z.string(), language: Language, type: z.enum(["stock", "cloned"]),
  status: z.enum(["pending", "processing", "ready", "failed", "disabled"]), created_at: Timestamp,
}).openapi("Voice");

// ---------------------------------------------------------------- personas (FR-PER-01)

const PersonaLlm = z.object({
  model: z.string().max(100).optional().openapi({ description: "Hosted model; empty for the platform default" }),
}).strict();

export const PersonaCreate = z.object({
  name: z.string().min(1).max(200),
  avatar_id: Id,
  voice_id: Id,
  language: Language.default("en"),
  system_prompt: z.string().max(20_000).default(""),
  greeting: z.string().max(2_000).default(""),
  llm: PersonaLlm.default({}),
}).strict().openapi("PersonaCreate");

export const PersonaUpdate = z.object({
  name: z.string().min(1).max(200),
  avatar_id: Id,
  voice_id: Id,
  language: Language,
  system_prompt: z.string().max(20_000),
  greeting: z.string().max(2_000),
  llm: PersonaLlm,
  status: z.enum(["active", "disabled"]),
}).partial().strict().refine((v) => Object.keys(v).length > 0, "Send at least one field").openapi("PersonaUpdate");

export const Persona = z.object({
  id: Id, name: z.string(), avatar_id: Id, voice_id: Id, language: Language, llm: PersonaLlm,
  system_prompt: z.string(), greeting: z.string(), status: z.enum(["active", "disabled"]),
  created_at: Timestamp, updated_at: Timestamp,
}).openapi("Persona");

// ---------------------------------------------------------------- sessions (FR-RTS-01, FR-AUTH-04)

export const SessionState = z.enum(["requested", "provisioning", "waiting_for_client", "active",
  "recovering", "ending", "ended", "failed"]);

export const SessionCreate = z.object({
  persona_id: Id,
  mode: z.enum(["3d", "2d", "audio_to_video"]).default("3d").openapi({ description:
    "3d: our hosted agent talks; the response has the room and a client token. audio_to_video: your own LiveKit "
    + "agent talks and drives the avatar through the LiveKit plugin (FR-DEV-02); the session is active from now, is "
    + "metered until you end it, and no room or token is issued. 2d is not live in v1.0" }),
  room: z.string().min(1).max(200).optional()
    .openapi({ description: "audio_to_video only: the name of the room your agent is in, for your records" }),
  end_user_ref: z.string().min(1).max(200).optional()
    .openapi({ description: "Your own reference for the end user; never shown to them" }),
}).strict().openapi("SessionCreate");

export const Session = z.object({
  id: Id, persona_id: Id, mode: z.enum(["3d", "2d", "audio_to_video"]), state: SessionState,
  room: z.string().nullable(), started_at: Timestamp.nullable(), ended_at: Timestamp.nullable(),
  end_reason: z.string().nullable(), active_seconds: z.number(), end_user_ref: z.string().nullable(),
  created_at: Timestamp,
}).openapi("Session");

export const SessionStarted = Session.extend({
  room_url: z.string().nullable().openapi({ description: "LiveKit server URL for the client SDK; null for audio_to_video" }),
  client_token: z.string().nullable().openapi({ description: "Join token for this one room. Give it to the browser; never give it an API key. Null for audio_to_video" }),
  client_token_expires_at: Timestamp.nullable(),
}).openapi("SessionStarted");

// ---------------------------------------------------------------- videos (FR-VID-01, 02)

export const VideoCreate = z.object({
  script: z.string().min(1).max(100_000),
  persona_id: Id.optional(),
  avatar_id: Id.optional(),
  ai_label: z.boolean().default(false).openapi({
    description: "Burn a visible \"AI-generated\" mark into the video. Every video is marked as AI-made in its C2PA manifest either way",
  }),
}).strict().refine((v) => Boolean(v.persona_id) !== Boolean(v.avatar_id), "Send exactly one of persona_id and avatar_id")
  .openapi("VideoCreate");

export const Video = z.object({
  id: Id, persona_id: Id.nullable(), avatar_id: Id.nullable(), script: z.string(),
  status: z.enum(["queued", "rendering", "completed", "failed", "cancelled"]),
  output_ref: z.string().nullable(), created_at: Timestamp, ai_label: z.boolean(),
  error: z.string().nullable().openapi({
    description: "Why the render failed, when status is failed, including a script blocked by content screening",
  }),
  download_url: z.string().url().optional()
    .openapi({ description: "MP4 with captions and C2PA, signed for 1 hour; GET /videos/{id} on a completed video only" }),
  captions_url: z.string().url().optional()
    .openapi({ description: "WebVTT captions, signed for 1 hour; GET /videos/{id} on a completed video only" }),
}).openapi("Video");

// ---------------------------------------------------------------- webhooks

export const WEBHOOK_EVENTS = ["avatar.ready", "video.completed", "session.ended", "consent.revoked"] as const;

export const WebhookCreate = z.object({
  url: z.string().max(2_000).openapi({ description: "Public HTTPS URL", example: "https://example.com/avatar-webhooks" }),
  events: z.array(z.enum(WEBHOOK_EVENTS)).min(1).transform((e) => [...new Set(e)]),
}).strict().openapi("WebhookCreate");

export const WebhookEndpoint = z.object({
  id: Id, url: z.string(), events: z.array(z.enum(WEBHOOK_EVENTS)), enabled: z.boolean(), created_at: Timestamp,
}).openapi("WebhookEndpoint");

export const WebhookEndpointCreated = WebhookEndpoint.extend({
  secret: z.string().openapi({ description: "Signing secret. Shown once; store it now" }),
}).openapi("WebhookEndpointCreated");
