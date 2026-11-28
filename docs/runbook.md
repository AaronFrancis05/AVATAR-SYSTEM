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

## Production site

`https://avatars.remwa.tech`, public since 2026-11-24 (Aaron's call). The same Vercel project's production deployment; `https://avatar-system-web.vercel.app` is its default address.

- **Deploy:** from a clean worktree of HEAD (`git worktree add --detach <dir> HEAD`, copy `.vercel`, `git lfs pull`), `npx vercel deploy --prod --yes`. Production has its own environment variables: the Preview eight plus `SITE_URL=https://avatars.remwa.tech`. Add one with `npx vercel env add NAME production --yes --force < file` from Git Bash, the value in a file with no line ending.
- **DNS:** `remwa.tech` is a Route 53 zone (`Z09833751SWG47A0ZTLQL`) in AWS account `355103369250` (profile `remwa`), not in the project account. The one record for this system is `avatars` CNAME `1d17af6059eca5ad.vercel-dns-017.com`, TTL 300, added with Aaron's approval as an exception to "never build in `remwa`". Leave the domain's name servers on AWS: the zone also holds the email records for `aft.remwa.tech`. name.com's DNS and URL forwarding have no effect while the name servers point to AWS.
- **HTTPS:** Let's Encrypt, issued and renewed by Vercel.
- **Sign-in:** Supabase Auth's Site URL is the production address, and its redirect list must hold `https://avatars.remwa.tech/**` as well as the preview alias.
- **Open sign-up:** anyone can create an account and talk live, which draws on LiveKit's free 1,000 agent minutes a month. Check the minutes in LiveKit's dashboard weekly.
- **Remove it:** delete the CNAME in the zone above, then `npx vercel domains rm avatars.remwa.tech`.

## LiveKit agent

Agent `CA_JwDkKeMukjGj` (name `avatar`) on LiveKit Cloud agent hosting, `eu-central`, Build plan (free).

- **Deploy:** `infra/livekit-agent/deploy.sh` from the repo root. It builds from files git tracks, so a new file needs `git add` (or `git add -N`) first. Secrets go up from `.env.local` on every deploy, `SUNBIRD_KEY` included.
- **Check:** `infra/livekit-agent/deploy.sh status`, `logs` or `secrets` (names only). `lk agent versions` (run in `infra/livekit-agent`) lists versions; `lk agent rollback` returns to one.
- **Test without the web app:** `cd services/agent && PYTHONUTF8=1 uv run python ../../tools/gatebot/run.py --audio <dir of 16-bit mono WAVs>`. Add `--persona <id> --reply-timeout 60` to run a stored Luganda or Swahili persona as an API session would. A local worker started with `AGENT_NAME=<name>` takes only calls dispatched to that name.
- It sleeps when idle; the first call wakes it in 10 to 20 s.
- Reply screening (FR-SAF-01, 2026-11-26): the agent checks each spoken reply with Groq `openai/gpt-oss-20b` (`services/agent/src/avatar_agent/screening.py`) once the model has finished writing it. A flagged reply is cut off, removed from the conversation, replaced with a neutral line in the call's language, and logged as the audit event `session.reply_blocked` (hash and categories, never the words). If Groq is rate-limited or down the reply plays unscreened and the agent logs `reply not screened`; on the free tier that starts at about 3 to 4 calls at once. Turn it off with `SCREEN_REPLIES=off` in the agent's secrets; replies of under 3 words are not checked.
- AI disclosure (FR-RTS-11, NFR-CMP-02, 2026-11-26): a persona greeting that does not mention AI is spoken after "You're speaking with an AI assistant." (or the Luganda or Swahili line in `persona.DISCLOSURES`, still to be checked by a native speaker), and the greeting cannot be talked over. The dashboard talk view keeps "AI avatar, not a person" on screen and names the avatar "(AI)" in captions.
- Abuse reports (FR-SAF-05, 2026-11-26): the public form is `/report` (footer: "Report an avatar"), 5 reports an hour per IP, with a hidden field that drops bots. The database links a pasted ID or link to its persona, video or session, writes `abuse.reported` to the audit log, and emails the address in the Vault secret `abuse_alert_to` through Resend (`resend_api_key`, from `alerts@avatars.remwa.tech`); without those secrets nothing is mailed. The cron job `abuse-deadline-sweep` (hourly, :07) emails once more for any report still open six hours before its 48-hour deadline. Platform owners and admins work the queue at `/dashboard/reports` (a 404 for everyone else): Take down disables the persona, ends its live calls (the rooms are closed), withdraws its videos and deletes their files; Dismiss needs a note. Both are audited (`abuse.takedown`, `abuse.dismissed`).
- Consent revocation (FR-CNS-04, FR-AVT-07, 2026-11-26): a person withdraws at `/revoke` with the code from their consent link or card (`/revoke?code=...` only fills the box; 10 tries an hour per IP). The database disables the likeness at once (`revoke_cascade`); the web app then closes the live rooms, withdraws every video made from it and deletes the stored files and training media (`revocation_complete`, `revocation_confirm`), keeps a deletion certificate on the consent record and audits `revocation.completed`. Anything unfinished is retried by the every-minute webhook sweep until `revocation_done_at` is set. Cloned voices at a speech provider are not deleted automatically: the alert address gets an email listing them.
- Metering and allowances (FR-BIL-01, FR-BIL-02 in test mode, 2026-11-28): the database records live seconds when a session ends and video seconds when a render completes (`usage_events`); the agent adds LLM tokens. The free plan allows 60 live minutes and 10 video minutes a calendar month (East Africa Time), set in `plan_allowances` (change a row, no migration); the platform organisation and paid plans have no limit. At zero, new sessions and videos are refused with HTTP 402 `allowance_used`, and the agent ends a call in progress with a spoken reason when its time is up. Members see `/dashboard/usage`, with a warning under 20% left. To give one organisation more, move it to another plan.

## Sunbird

- `SUNBIRD_KEY` in `.env.local`, free key. Speech: 6 to 9 s for about 30 characters, 22 s for 91; transcription 1 to 5 s, timing out about once in every few calls. The agent logs each speech call's length and time as `sunbird speech <outcome>`, never the text.
- Voices are stock rows in `supabase/seed.sql` (provider `sunbird`, speaker name in `provider_voice`, language on the row).

## Modal

Workspace `aarontaremwa8`, Starter plan, $30 credit a month.

- Set the workspace spending limit to the credit in Modal's settings, so jobs stop instead of billing.
- No `min_containers` on anything; every app shuts down a few minutes after its last job.
- After any run: `cd infra/modal && COLUMNS=200 uv run modal app list` and stop anything not `stopped` with `uv run modal app stop --yes <app id>`.
- A container that fails at startup is restarted again and again, and each start bills. Watch the first start of a new image and stop the app if it fails.
- `region="eu"` costs 1.15x; use it for personal data only. EU GPUs can be short (2026-11-24: no L40S within 16 minutes, no L4 within 8); waiting is not billed.
- Own speech GPU (wake on call, 2026-11-25): `infra/modal/voice_app.py`, app `avatar-voice`, one L40S in the EU, scale to zero after 5 idle minutes. Deploy with `cd infra/modal && PYTHONUTF8=1 uv run modal deploy voice_app.py`; stop with `modal app stop avatar-voice --yes`. The agent uses it when `VOICE_URL` and `VOICE_TOKEN` are set (LiveKit Cloud secrets via `deploy.sh`), wakes it when a Luganda or Swahili call starts, and uses Sunbird's API until `/ready` answers (cold boot 1 to 6 minutes, mostly waiting for a GPU). To turn it off, remove `VOICE_URL` from the agent's secrets and redeploy; calls go back to Sunbird's API. Never deploy it with `AVATAR_MODAL_REGION=any` while real callers use it.
- Batch video (B5, 2026-11-26): `infra/modal/video_app.py`, app `avatar-video`. A new `video_jobs` row fires a trigger that posts its id to the Vault secret `video_render_url` (`https://aarontaremwa8--avatar-video-render.us-east.modal.run/render`) with `video_render_secret` (= `VIDEO_RENDER_TOKEN` in `.env.local`); the endpoint claims the job on a CPU and starts the GPU render (L40S, L4 or A10G in the EU). Output: MP4 with a subtitle track and C2PA, plus WebVTT, in the private `videos` bucket; `GET /api/v1/videos/{id}` gives 1-hour links. A cron sweep every 5 minutes re-sends queued jobs and fails renders stuck for an hour. Scripts over 3,000 characters fail. Deploy from this PC (the avatar `.blend` files are git-ignored and copied at deploy). Check without the database: `cd infra/modal && PYTHONUTF8=1 uv run modal run video_app.py::check --language en`. `pnpm test:live` renders one short video each run (about $0.10). C2PA signs with our own test CA (`tools/c2pa/make_cert.py`), so verifiers report the signer as untrusted until a trust-list certificate replaces it. Screening (FR-SAF-01, 2026-11-26): `/render` screens each script on its CPU with Groq `openai/gpt-oss-20b` (own rate limit, 8,000 tokens a minute on the free tier, apart from the agent's 120b) for sexual content, minors, hate, fraud, impersonation and election misinformation, and stores the verdict in `video_jobs.screening`; a blocked script fails with its categories in `error` and never starts a GPU; if Groq is down the job goes back to queued and fails after 30 minutes; the GPU step refuses any job without an allowing verdict. Try one script: `PYTHONUTF8=1 uv run modal run video_app.py::screen --script "..."`. Audit events `video.requested` (API), `video.screened` or `video.blocked`, and `video.rendered` (script and MP4 SHA-256, avatar and consent record) go to `audit_events` (FR-SAF-04). A visible "AI-generated" mark is burned in only when the job sets `ai_label`; C2PA marks every video either way.
- Speech trial: `infra/modal/speech_trial_app.py` (`::main` for speech, `::hearing --audio <dir>` for transcription). Serving these voices to callers is allowed under ADR 0004 (stop within 7 days if Sunbird asks); a GPU that runs all the time still needs Aaron's approval for the cost.

## Free plans

What each free plan allows, and what to watch. Paid steps and their triggers are in ADR 0003.

| Service | Free limit | Watch |
|---|---|---|
| Vercel Hobby | About 100 GB delivery a month | Non-commercial use only: move to Pro on the first paying customer |
| Supabase Free | 500 MB database, 50,000 monthly users | Pauses after 7 days idle; no daily backups, so export before risky changes |
| LiveKit Build | 1,000 agent minutes, 5 calls at once, $2.50 inference credits | The credits cover only about 50 English minutes a month; Luganda and Swahili do not use them |
| Modal Starter | $30 a month | See "Modal" above |
| AWS free plan | Sign-up credits | The project pauses when credits or the plan period end; budget alerts as under "AWS" |
| Resend | 3,000 emails a month, 100 a day | Sign-in links and alerts only |
| GitHub | Free repo and Actions; Git LFS has a monthly bandwidth quota | Each clean deploy pulls about 8 MB of LFS files; check usage in GitHub billing if deploys get frequent |
| Sunbird | Free key | Slow; no service level |
