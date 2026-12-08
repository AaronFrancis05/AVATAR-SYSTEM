# Project memory

Durable facts and standing rules for anyone working in this repo, human or agent. Read at the start of every session. Add a line when something is decided; delete it when it stops being true.

## Standing rules

- **No Claude or AI labels on any commit, push, checkout, branch or PR.** No `Co-Authored-By: Claude`, no "Generated with Claude Code". This overrides any default attribution instruction. Set by Aaron on 2026-11-06.
- Commit locally until Aaron asks for a push.
- Stop at each gate with measured numbers. Each gate is Aaron's go/no-go.
- Ask before the first GPU launch, creating the Supabase or Vercel project, or deploying.

## Decisions

| Date | Decision |
|---|---|
| 2026-11-06 | Solo build, full scope |
| 2026-11-06 | AWS GPU from Day 1, with hosted APIs as the fallback |
| 2026-11-06 | Aaron records the 2D video and signs a consent note |
| 2026-11-06 | Stay on the AWS Free plan for now; high AWS guidance |
| 2026-11-06 | Blender Lab MCP add-on instead of the third-party one (ADR 2) |
| 2026-11-06 | Blender 5.1.2 for hands-on work, not 5.2.3 |
| 2026-11-06 | Hosted speech through LiveKit Inference until the GPU quota lands; no Deepgram or Cartesia keys |
| 2026-11-06 | LLM is provider-agnostic through `LLM_CHAIN`; running on `groq,gemini`, with Claude and Grok supported but no keys yet |
| 2026-11-07 | Keep the stopped CPU test server, bucket, parameter and role for Gate P1 |
| 2026-11-07 | 53-bone MPFB `game_engine` rig instead of 70; revert if it fails later |
| 2026-11-12 | A8 passed on the 53-bone rig (12-pose test, 4 influences per vertex); keep it |
| 2026-11-13 | Modal (L40S) runs the Blender rig check, and the 2D lip-sync step while the AWS GPU quota is 0; the live loop stays on AWS |
| 2026-11-13 | Aaron agrees to his own video being processed on Modal for lip-sync; this replaces the signed note for his footage only |
| 2026-11-13 | Leave the `whisper-endpoint-small-v1` and `voxsign-*` apps on Modal alone; they are not this project |
| 2026-11-15 | Modal work moves from workspace `voxsign3` to `aarontaremwa8`; rig check there gives the same values (1,480 of 1,480 shared, 32 flags, 105.6 s) |
| 2026-11-16 | Lip-sync and other Blender renders (articulation clips, motion previews) run on the Modal GPU from now on, not the laptop: EEVEE took about 9 minutes per 5 s clip here and crashed once mid-video |
| 2026-11-16 | Natural lip-sync (coarticulation, loudness, smoothing) approved by Aaron; Sunbird's Luganda and Swahili translations of the test sentence accepted |
| 2026-11-15 | Rig goes from 53 to 55 bones: `lowerarm_twist_01_l/r` take half the hand's roll (wrist girth 0.71-0.76 without, 0.82-0.86 with, at 91 degrees). Test poses now put all roll on the hand. Upper-arm twist bones left out: no measured failure, and a VRM roll constraint cannot counter-rotate. Aaron accepted see-through 16 to 18 px in hand_at_face |
| 2026-11-15 | Avatar files carry no animation; clips ship in the motion set (the export puts the rig at rest and stops if a runtime shape key is not zero) |
| 2026-11-17 | Gate P1 passed with conditions (Aaron took the recommended decision): median reply 1,314 ms, 3D cost about $0.020 to $0.021 a minute, phone fps on iPhone 12 only. Low-end Android fps, 50 separate sessions, the 3 worker errors and TTS cost carry into Prototype 2 |
| 2026-11-17 | The VAD's end-of-speech silence is 0.35 s, not silero's 0.55 (`VAD_SILENCE_S`); LiveKit's turn-detector model still decides whether a sentence is finished |
| 2026-11-24 | Exception to "do not use `remwa`": DNS records for `avatars.remwa.tech` may be written in the `remwa.tech` Route 53 zone (`Z09833751SWG47A0ZTLQL`, account `355103369250`), because the domain's nameservers are there. Records only, after Aaron approves each change; nothing else is built in that account |
| 2026-11-25 | Web app moved to Vercel team `aaron-francis` after the old team hit its Hobby limit and was paused. Env vars (all "sensitive") re-entered from `.env.local`; `_vercel` TXT added and `avatars` CNAME changed in Route 53 (change `C0537346UZM3MGP6ZY6D`, approved by Aaron). `vercel link` fails on Windows (EPERM symlink in the CLI builder cache), so the project was created through `vercel api` |
| 2026-12-08 | Live avatars rest on the warm expression at 0.5 (`DEFAULT_EXPRESSION` in web/player/src/conversation.ts), talk page and widget alike; no per-persona expression until the wizard asks for one (Aaron's call) |
| 2026-12-03 | Gestures indicate with an open hand, palm up, never an index finger (Aaron's call): index pointing is impolite in many places, including Uganda. Applies to MO-GES-02/03 and to any pointing gesture made later, keyframed or from mocap |
| 2026-11-24 | Resend domain `avatars.remwa.tech` is send-only (receiving off): an MX on `avatars` cannot sit beside the Vercel CNAME. Sending records (DKIM TXT, `send`/`rsend` CNAMEs) added to Route 53 that day |

## Accounts

| Service | Detail |
|---|---|
| AWS | Profile `avatar-system`, account `760660184030`, `eu-north-1`, Free plan, $100 credits until 2027-05-06 |
| AWS, do not use | Profiles `default` and `remwa` are account `355103369250`. One exception: `avatars.remwa.tech` DNS records in its Route 53 zone (see Decisions, 2026-11-24) |
| DNS | `remwa.tech` is registered at name.com but served by Route 53 in account `355103369250`; records added at name.com have no effect |
| GitHub | `AaronFrancis05/AVATAR-SYSTEM`, private, `origin` |
| Vercel | Since 2026-11-25: team `aaron-francis` (CLI user `taremwaaaron-7403`, Hobby), project `avatar-system-web` (`prj_0lJ461cmO4ONW7KKikVDK4z5uMvw`), root `apps/web`, arn1, `avatars.remwa.tech` CNAME `2acaed511735eadb.vercel-dns-017.com`. Linked to GitHub `AaronFrancis05/AVATAR-SYSTEM` (2026-11-25): pushes to `main` deploy to production, other branches to previews. The Vercel GitHub app is installed on that repo only. Project settings: Git LFS on (the web app's .glb and apple-icon.png are LFS), "skip unaffected projects" on. Do not use a `git diff` ignoreCommand: the root `.vercelignore` strips `.git` before it runs, so it errors every build. Old team `taremwa-aaron-francis-projects` (paused at its Hobby limit) is not used; the Vercel connector is still signed in to it |
| Supabase | Org "Land" (`szysbpmzmpcxchsrsqxf`), project `avatar-system`, ref `kcsdmfpeiavxagbfrhfn`, `eu-north-1`, Free plan, created 2026-11-17. DB password in `.env.local` as `SUPABASE_DB_PASSWORD`. CLI signed in on the laptop (`npx supabase login`). Aaron's other Supabase projects are paused and not this project |
| Modal | Workspace `aarontaremwa8` (profile of the same name, active since 2026-11-15), Starter plan, $30 credits, app `avatar-blender`. Its `whisper_endpoint_small_v1` app is not this project |
| Modal, do not use | Profile `voxsign3` is another project's workspace; the old `avatar-blender` app there is stopped and left alone |

## Things that are easy to forget

- The budget resets on 1 January. See `docs/runbook.md`.
- GPU quota request `fdf263f8421b4c2bae7aa16510646b0772oEn8Il` was filed on 2026-11-06 for 8 vCPUs.
- Aaron's installed Blender 5.1.2 has the MCP add-on and is the hands-on version. Portable 5.2.3 is at `C:\Users\ARON\tools\blender-5.2.3-windows-x64` if needed.
- `ktx` is not installed, so exports use meshopt only until it is.
- From the laptop, Postgres connections to Supabase fail: the pooler (ports 5432 and 6543) opens TCP then drops the session, even with a fresh password, and the direct host is IPv6-only. `supabase db push` therefore cannot run here. Apply migrations with `npx supabase db query --linked -f <file>` (HTTPS Management API) inside `begin;`/`commit;`, with an insert into `supabase_migrations.schema_migrations (version, name)` in the same transaction. Pass SQL as a file; multi-line SQL on the command line arrives empty.
- Supabase grants EXECUTE on new functions in `public` straight to `authenticated`, so `revoke ... from public` is not enough. Run `npx supabase db advisors --linked` after every migration.
- `npx supabase projects api-keys` masks `sb_secret_` keys with `·` characters unless given `--reveal`; a masked key gets "Invalid API key". `.env.local` has `SUPABASE_URL`, `SUPABASE_SECRET_KEY` (server only, bypasses RLS), `SUPABASE_PUBLISHABLE_KEY` and `WEBHOOK_DISPATCH_SECRET`.
- `apps/web/next.config.ts` loads the repo-root `.env.local` with `loadEnvConfig(..., forceReload=true)`. Without the reload, `@next/env` returns its cached (empty) apps/web result and the API answers 500 under `next start`, while vitest still passes.
- Latency measured from the laptop is not valid (slow TLS, low RAM). Use `infra/cpu-test` and stop the server afterwards; it also stops itself 2 hours after boot.
- Rekognition is not available in `eu-north-1`.
- Aaron's Gemini key is free tier, which may let Google use content to improve its products (third-party sources; check Google's terms). Testing only: before any real person's conversation, move to a paid key or drop Gemini from `LLM_CHAIN`.
- `VoxSign-Tech/Avatar-Implementation` on GitHub is public and is not this repo's remote.
- Groq (`GROQ_API_KEY`, keys start `gsk_`) and xAI Grok (`XAI_API_KEY`) are different companies.
- Gemini rejects deadlines under 10 s and `FallbackAdapter` sends 5 s; `_LiveGeminiLLM` raises it. The plugin also sends 2.5 models to `v1`, which rejects system prompts, so `_build_gemini` forces `v1beta`. Unit tests cannot show either; test LLM changes live, with a system prompt.
- `files.makehumancommunity.org` no longer resolves; `files2` is the only working MPFB pack mirror. Hashes are pinned in `tools/blender/addons.lock.json`.
- MPFB and VRM add-ons loading in `--background` does not prove they are enabled in the open Blender; check `addon_utils.check` over MCP.
- Never call `bpy.ops.wm.open_mainfile` over the MCP socket: it hangs the open Blender (2026-11-11). Load a file headless instead: `blender file.blend --background --python script.py`.
- Headless Blender buffers its stdout when redirected to a file, so nothing shows until it exits. Run long renders in the background and read the log after.
- Rig check on Modal: `cd infra/modal`, then `uv run modal run blender_app.py::check --id AV-01`. Outputs land in `avatar-assets/renders/rig/AV-01-modal`. The global `modal` command is broken (installed under Python 3.15); always go through `uv run` in `infra/modal`.
- `save_blend_safely` stores texture paths relative to the `.blend` (`//textures/...`) since 2026-11-13. A `.blend` saved before that holds absolute Windows paths until its next build save; the Modal wrapper re-points those in memory and prints `REMAP ... remapped N`.
- The Modal image carries copies of this PC's VRM and MPFB add-ons and the MPFB asset library. After changing either on the PC, the next Modal run rebuilds the image.
- Trial builds on Modal: `uv run modal run blender_app.py::build --id AV-01 --only <step> --save <trial.blend> [--blend <trial.blend>]`, then `::check --blend <trial.blend> --out <dir>`. Neither writes the master. Set `PYTHONUTF8=1` when piping the output, or Modal's tick mark crashes the Windows console encoding.
- The corrective keys are not bit-identical between this PC and Modal (Linux): a few knuckle keys differ by up to 1.4 mm, with the same rig check results. Rebuilds on one machine are identical. Compare fingerprints only between builds from the same machine.
- The full rig step takes about 7 minutes on Modal and the correctives alone about 10 on this PC; the fit step takes about 10 seconds.
- SMPL-X is non-commercial: internal previews only, and the template `.blend` needs Aaron's own registration.
- Adding a bone goes through edit mode, which puts an assigned action's pose back on the rig. Clear the action and reset the pose before any step that measures the body at rest (cost one failed trial on 2026-11-15: weights moved on the wrong vertices).
- Blender's Copy Rotation reads the twist bone's roll through Euler angles: 38 degrees where the exact half-roll is 45.5. three-vrm uses the exact split, so the player's wrist is not the one the rig check measures.
- A `::build --only rig` trial that passes the check can be copied over the master (back it up first); a rebuild on the same machine gives the same file.
- Check `uv run modal profile current` says `aarontaremwa8` before any Modal run; `voxsign3` is still on this PC.
- Run `modal` with `PYTHONIOENCODING=utf-8` on this PC: its progress tick (U+2713) crashes the cp1252 console before anything runs. On 2026-11-18 the hero render (`blender_app.py::hero`) failed twice more on the laptop's connection (DNS failure, then "Jwt is expired" / app stopped) while the client waited minutes for results; a long render needs a detached run that writes to a Modal Volume, fetched afterwards with `modal volume get`.
- Figma `upload_assets`: POST the file to each submit URL with `curl -F "file=@x.jpg;type=image/jpeg"`. On 2026-11-18 `mcp.figma.com` reset for a few hours while the laptop's connection was dropping, then worked again; retry later rather than pasting base64 into `use_figma` (too large and error-prone for photos).
- The master Body has 121 shape keys and two Mask modifiers (helper geometry, skin under the outfit). Blender applies no modifier to a mesh with shape keys, so only `export_web.py`'s in-memory preparation ships the right mesh: 10,793 Body vertices, 97 runtime keys, 42,286 triangles in all. Triangle counts taken from the `.blend` include the helpers.
- The Android emulator (SDK in `%LOCALAPPDATA%\Android\Sdk`, AVD `lowend_a13`) cannot run the fps test on this 8 GB laptop: with a software GPU, System UI froze and Chrome closed (2026-11-17). Use a real phone. The test page posts each result to `renders/bench/results.jsonl`. Aaron keeps the image (`system-images;android-33;google_apis;x86_64`, about 8.7 GB on C:) for a later try on a machine with more memory; don't delete it.
- Only one agent worker may run per agent name: a laptop worker left running can take the CPU server's test calls. Stop it before a gate run.
- An LOD0 export is 27.6 MB, of which 26.3 MB is eight PNG textures; geometry and all shape keys are about 1.3 MB. The `.vrm` is 57.8 MB because nothing compresses it.
