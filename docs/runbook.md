# Runbook

## AWS

- Always `--profile avatar-system`. Project account `760660184030`, Region `eu-north-1`. Free plan, $100 credits, expires 2027-05-06. If credits run out, the project must upgrade to continue.
- Sign in again: `aws login --region eu-north-1 --profile avatar-system`
- Check the GPU quota request:
  `aws service-quotas get-requested-service-quota-change --request-id fdf263f8421b4c2bae7aa16510646b0772oEn8Il --profile avatar-system --region eu-north-1`
- Budget `avatar-system-credits` emails at $25, $50 and $75 of gross spend. It ignores credits on purpose, otherwise it would read $0 while the credits drain.
  - **It resets on 1 January**, because AWS anchors annual budgets to the calendar year. In January, lower the thresholds by what was spent in 2026.
  - Alerts can lag by up to a day, so they do not replace stopping instances.
- A forgotten g6.xlarge burns about a fifth of the credits per day. Stop every GPU instance at the end of each day.

## Blender

- The MCP add-on listens on `localhost:9876` only. Never expose it. One client at a time.
- Save the `.blend` before any script run.

## Supabase and the API

Project `avatar-system` (`kcsdmfpeiavxagbfrhfn`, eu-north-1). Keys and the database password are in `.env.local`.

- **Migrations:**
  - From this laptop, Postgres connections to Supabase are dropped, so `supabase db push` fails. Each new file in `supabase/migrations` goes through the HTTPS API instead: wrap it in `begin;` and `commit;`, add `insert into supabase_migrations.schema_migrations (version, name) values ('<version>', '<name>');` before the `commit;`, and run `npx supabase db query --linked -f <file>`.
  - Then run `npx supabase db advisors --linked` and read every warning.
  - `pnpm --filter @avatar/db test` must pass first.
- **Stock library:** `supabase/seed.sql`. It is safe to run again, the same way.
- **Tests:**
  - `pnpm --filter @avatar/web test` runs the unit tests.
  - `pnpm --filter @avatar/web test:live` runs the API against the live project, in two throwaway organisations it deletes afterwards. It takes about 70 s from the laptop.
- **Webhook scheduler:**
  - Retries need `/api/internal/webhooks/dispatch` called every minute, with `Authorization: Bearer $WEBHOOK_DISPATCH_SECRET`. Supabase `pg_cron` plus `pg_net` call it (`20261118150000_webhook_scheduler.sql`); Vercel's own cron runs only daily on the Hobby plan.
  - The target comes from three Vault secrets: `webhook_dispatch_url`, `webhook_dispatch_secret` and `vercel_bypass_secret`. Set them with `vault.create_secret` or `vault.update_secret` from a temporary SQL file, never from the command line.
  - Check it: `select created, status_code, left(content, 80) from net._http_response order by created desc limit 5;` should show 200 every minute.
  - Without it, deliveries still go out straight after the API call that caused them; only retries wait.

## Vercel preview

Project `avatar-system-web` (`prj_on96oVpCwS9zL0tiheOnCuAtQexb`) in team `taremwa-aaron-francis-projects`, Hobby, functions in `arn1` (Stockholm). Root directory `apps/web`; build settings in `apps/web/vercel.json`.

- **Deploy:** from the repo root, `npx vercel deploy --yes --target preview`, then `npx vercel alias set <deployment-url> avatar-system-web-preview.vercel.app`. The scheduler and Supabase Auth use the alias, so move it on every deploy. Always pass `--target preview`: the very first deploy was labelled Production without it.
- **What is uploaded:** only what `.vercelignore` lets through (workspace files, `apps/web`, and the manifests pnpm checks). Never `.env*`.
- **Protection:** every URL, the alias included, needs a Vercel sign-in. Automation sends `x-vercel-protection-bypass: $VERCEL_BYPASS_SECRET` (in `.env.local` and Vault). When checking protection, do not follow redirects: it answers 302 to the Vercel login, and that login page returns 200.
- **Environment variables (Preview):** the seven the app reads (`SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_PUBLISHABLE_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `WEBHOOK_DISPATCH_SECRET`), plus `ENABLE_EXPERIMENTAL_COREPACK=1` so Vercel uses the pinned pnpm 12. Feed each value from a file with no line ending: `cmd /c "npx vercel env add NAME --environment preview --yes --force < file"`. A PowerShell pipe leaves a trailing CR in the value, which broke the dispatch secret. Never run `vercel env pull`; it overwrites `.env.local`.
- **Sign-in:** Supabase Auth (Authentication, then URL Configuration) has Site URL `https://avatar-system-web-preview.vercel.app` and the redirect `https://avatar-system-web-preview.vercel.app/**`. If the address the app asks for is not on that list, Supabase silently sends the magic link to the Site URL instead (it was the `localhost:3000` default, and the sign-in failed there). A new address, such as production, needs adding there first.
- **This PC:** `vercel link` fails here (Windows refuses the symlinks its framework detection makes), so `.vercel/project.json` was written by hand and the project was created with `vercel api`. Deploys work.
- **Session start time (FR-RTS-01):** `REMOTE_API_BASE=https://avatar-system-web-preview.vercel.app pnpm --filter @avatar/web exec vitest run --mode live test/remote.live.test.ts`. It reads `Server-Timing: app`, the handler's own time on Vercel.
- **Stuck deliveries:** `select id, event, attempts, last_status, last_error, next_attempt_at from webhook_deliveries where status = 'pending' order by next_attempt_at;`
