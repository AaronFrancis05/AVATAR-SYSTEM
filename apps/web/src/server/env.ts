// Server-side settings. Locally they come from the repo's .env.local (next.config.ts, vitest
// config); on Vercel from the project's environment variables. Never imported by client code.

function need(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not set (.env.local at the repo root, or the host's settings)`);
  return value;
}

export const env = {
  get supabaseUrl() { return need("SUPABASE_URL"); },
  /** sb_secret_… key: bypasses row-level security, so every query scopes by organisation itself. */
  get supabaseSecretKey() { return need("SUPABASE_SECRET_KEY"); },
  /** sb_publishable_… key: dashboard users' own sessions, so row-level security applies. */
  get supabasePublishableKey() { return need("SUPABASE_PUBLISHABLE_KEY"); },
  get livekitUrl() { return need("LIVEKIT_URL"); },
  get livekitApiKey() { return need("LIVEKIT_API_KEY"); },
  get livekitApiSecret() { return need("LIVEKIT_API_SECRET"); },
  /** Shared secret for the scheduler that calls the webhook sender. */
  get webhookDispatchSecret() { return need("WEBHOOK_DISPATCH_SECRET"); },
  /** "off" stops API calls from sending webhooks straight away (tests); the scheduler still does. */
  get inlineWebhookDispatch() { return process.env.WEBHOOK_INLINE_DISPATCH !== "off"; },
};
