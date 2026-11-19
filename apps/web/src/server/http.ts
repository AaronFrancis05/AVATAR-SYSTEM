import { after } from "next/server";
import { z } from "zod";

/** An error the caller is meant to see: `{ "error": { "code", "message", "details"? } }`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details?: unknown,
  ) {
    super(message);
  }
}

export type RouteContext<P extends Record<string, string> = Record<string, string>> = { params: Promise<P> };
type Handler<P extends Record<string, string>> = (req: Request, ctx: RouteContext<P>) => Promise<Response>;

const NO_STORE = { "cache-control": "no-store" };

export function json(body: unknown, status = 200): Response {
  return Response.json(body, { status, headers: NO_STORE });
}

export function errorResponse(e: unknown): Response {
  if (e instanceof ApiError) {
    if (e.status >= 500) console.error("api error", e.code, e.message, e.details);
    const details = e.status >= 500 ? undefined : e.details;
    return json({ error: { code: e.code, message: e.message, ...(details === undefined ? {} : { details }) } }, e.status);
  }
  if (e instanceof z.ZodError) {
    return json({ error: { code: "invalid_request", message: "The request does not match the schema",
      details: e.issues.map((i) => ({ path: i.path.join("."), message: i.message })) } }, 400);
  }
  console.error("unhandled api error", e);
  return json({ error: { code: "internal", message: "Internal error" } }, 500);
}

interface RateInfo {
  limit: number;
  remaining: number;
  resetS: number;
}
const rates = new WeakMap<Request, RateInfo>();

/** Records the caller's rate-limit state; handle() puts it on whatever response goes out. */
export function setRateHeaders(req: Request, info: RateInfo): void {
  rates.set(req, info);
}

function withRate(req: Request, res: Response): Response {
  const info = rates.get(req);
  if (!info) return res;
  res.headers.set("ratelimit-limit", String(info.limit));
  res.headers.set("ratelimit-remaining", String(info.remaining));
  res.headers.set("ratelimit-reset", String(info.resetS));
  if (res.status === 429) res.headers.set("retry-after", String(Math.max(1, info.resetS)));
  return res;
}

/**
 * Wraps a route handler so every failure comes back in the one error shape. `Server-Timing`
 * carries the handler's own time, so a caller far away can tell server time from network
 * time (FR-RTS-01 session start, NFR-OBS-01).
 */
export function handle<P extends Record<string, string> = Record<string, string>>(fn: Handler<P>): Handler<P> {
  return async (req, ctx) => {
    const t0 = performance.now();
    let res: Response;
    try {
      res = withRate(req, await fn(req, ctx));
    } catch (e) {
      res = withRate(req, errorResponse(e));
    }
    res.headers.set("server-timing", `app;dur=${(performance.now() - t0).toFixed(1)}`);
    return res;
  };
}

export async function readBody<S extends z.ZodType>(req: Request, schema: S): Promise<z.infer<S>> {
  let raw: unknown;
  try {
    raw = await req.json();
  } catch {
    throw new ApiError(400, "invalid_json", "The body must be JSON");
  }
  return schema.parse(raw);
}

export function readQuery<S extends z.ZodType>(req: Request, schema: S): z.infer<S> {
  return schema.parse(Object.fromEntries(new URL(req.url).searchParams));
}

export const UUID = z.uuid();

export async function idParam(ctx: RouteContext<{ id: string }>, what: string): Promise<string> {
  const { id } = await ctx.params;
  if (!UUID.safeParse(id).success) throw new ApiError(404, "not_found", `${what} not found`);
  return id;
}

/**
 * Runs work after the response is sent (Vercel keeps the function alive for it). Outside a
 * request, as in tests, it just starts the work.
 */
export function defer(task: () => Promise<unknown>): void {
  const run = () => task().catch((e) => console.error("deferred task failed", e));
  try {
    after(run);
  } catch {
    void run();
  }
}
