import { retryAgentCors, retryAgentPreflight } from "@/server/handlers/sessions";

export const dynamic = "force-dynamic";

// Called from customers' pages by the web SDK, with the client token and no cookies.
export async function POST(req: Request): Promise<Response> {
  return retryAgentCors(req);
}

export async function OPTIONS(): Promise<Response> {
  return retryAgentPreflight();
}
