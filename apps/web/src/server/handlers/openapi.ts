import { OpenAPIRegistry, OpenApiGeneratorV31, type RouteConfig } from "@asteasolutions/zod-to-openapi";
import { z } from "zod";
import { json } from "../http";
import {
  Avatar, ErrorBody, ListQuery, listOf, Persona, PersonaCreate, PersonaUpdate, Session, SessionCreate,
  SessionStarted, Video, VideoCreate, Voice, WebhookCreate, WebhookEndpoint, WebhookEndpointCreated,
} from "../schemas";

// The REST v1 contract, generated from the schemas the handlers parse with.

const registry = new OpenAPIRegistry();
registry.registerComponent("securitySchemes", "apiKey", {
  type: "http", scheme: "bearer",
  description: "An API key, `av_test_…` or `av_live_…`. Server-side only; browsers get client tokens from POST /sessions",
});

const IdPath = z.object({ id: z.uuid() });
const errors = {
  400: { description: "Malformed request", content: { "application/json": { schema: ErrorBody } } },
  401: { description: "Missing or invalid API key", content: { "application/json": { schema: ErrorBody } } },
  404: { description: "Not found in your organisation", content: { "application/json": { schema: ErrorBody } } },
  422: { description: "Refused by a rule (consent, persona, URL guard)", content: { "application/json": { schema: ErrorBody } } },
};
const body = (schema: z.ZodType) => ({ content: { "application/json": { schema } } });
const ok = (description: string, schema: z.ZodType) => ({ description, content: { "application/json": { schema } } });

function route(r: Omit<RouteConfig, "security" | "responses"> & { responses: RouteConfig["responses"] }) {
  registry.registerPath({ ...r, security: [{ apiKey: [] }], responses: { ...r.responses, ...errors } });
}

route({ method: "get", path: "/avatars", tags: ["Catalogue"], summary: "List your avatars and the stock library",
  request: { query: ListQuery }, responses: { 200: ok("Avatars", listOf(Avatar)) } });
route({ method: "get", path: "/voices", tags: ["Catalogue"], summary: "List your voices and the stock voices",
  request: { query: ListQuery }, responses: { 200: ok("Voices", listOf(Voice)) } });

route({ method: "post", path: "/personas", tags: ["Personas"], summary: "Create a persona",
  request: { body: body(PersonaCreate) }, responses: { 201: ok("Created", Persona) } });
route({ method: "get", path: "/personas", tags: ["Personas"], summary: "List personas",
  request: { query: ListQuery }, responses: { 200: ok("Personas", listOf(Persona)) } });
route({ method: "get", path: "/personas/{id}", tags: ["Personas"], summary: "Get a persona",
  request: { params: IdPath }, responses: { 200: ok("Persona", Persona) } });
route({ method: "patch", path: "/personas/{id}", tags: ["Personas"], summary: "Update or disable a persona",
  request: { params: IdPath, body: body(PersonaUpdate) }, responses: { 200: ok("Updated", Persona) } });

route({ method: "post", path: "/sessions", tags: ["Sessions"], summary: "Start a real-time session",
  description: "Returns the room URL and a client token valid 10 minutes for joining. Pass both to the browser SDK.",
  request: { body: body(SessionCreate) }, responses: { 201: ok("Started", SessionStarted) } });
route({ method: "get", path: "/sessions", tags: ["Sessions"], summary: "List sessions",
  request: { query: ListQuery }, responses: { 200: ok("Sessions", listOf(Session)) } });
route({ method: "get", path: "/sessions/{id}", tags: ["Sessions"], summary: "Get a session",
  request: { params: IdPath }, responses: { 200: ok("Session", Session) } });
route({ method: "post", path: "/sessions/{id}/end", tags: ["Sessions"], summary: "End a session",
  description: "Disconnects the end user and the avatar and sends session.ended. Ending an ended session returns it unchanged.",
  request: { params: IdPath }, responses: { 200: ok("Ended", Session) } });

route({ method: "post", path: "/videos", tags: ["Videos"], summary: "Queue a video",
  request: { body: body(VideoCreate) }, responses: { 201: ok("Queued", Video) } });
route({ method: "get", path: "/videos", tags: ["Videos"], summary: "List videos",
  request: { query: ListQuery }, responses: { 200: ok("Videos", listOf(Video)) } });
route({ method: "get", path: "/videos/{id}", tags: ["Videos"], summary: "Get a video's status",
  request: { params: IdPath }, responses: { 200: ok("Video", Video) } });

route({ method: "post", path: "/webhooks", tags: ["Webhooks"], summary: "Add a webhook endpoint",
  description: "The response carries the signing secret, shown this once. Each delivery has headers Avatar-Event, " +
    "Avatar-Delivery (dedupe on it: delivery is at least once) and Avatar-Signature: t=<unix seconds>,v1=<hex " +
    "HMAC-SHA256 of \"<t>.<raw body>\" with the secret>. Reject a t more than 5 minutes off. Failed deliveries " +
    "are retried after 1, 5, 30, 120 and 480 minutes.",
  request: { body: body(WebhookCreate) }, responses: { 201: ok("Created", WebhookEndpointCreated) } });
route({ method: "get", path: "/webhooks", tags: ["Webhooks"], summary: "List webhook endpoints",
  request: { query: ListQuery }, responses: { 200: ok("Endpoints", listOf(WebhookEndpoint)) } });
route({ method: "delete", path: "/webhooks/{id}", tags: ["Webhooks"], summary: "Remove a webhook endpoint",
  request: { params: IdPath }, responses: { 204: { description: "Removed" } } });

let doc: unknown;

export function openApiDocument(): unknown {
  doc ??= new OpenApiGeneratorV31(registry.definitions).generateDocument({
    openapi: "3.1.0",
    info: { title: "Avatar Platform API", version: "1.0.0",
      description: "REST v1. Errors are `{ \"error\": { \"code\", \"message\", \"details\"? } }`. Lists are newest first; " +
        "page with `before` set to the last item's created_at." },
    servers: [{ url: "/api/v1" }],
  });
  return doc;
}

export async function getOpenApi(): Promise<Response> {
  return json(openApiDocument());
}
