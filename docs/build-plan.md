# Avatar System: build plan

## Context

You asked me to architect and build the system in `Avatar-System-Development-Plan.pdf`: a live talking-avatar platform, shipped in three releases over 5 days, each behind a go/no-go gate. You also asked me to set up the Agent Toolkit for AWS on the new Golden Hour Code project.

The workspace is empty, so everything is new.

**Which document wins:** the Development Plan (6 Nov) sets scope and timing. The Requirements Pack (9 Oct) sets behaviour wherever the plan is silent: requirement IDs, thresholds, API shape, data rules, session states. Where the two clash, or where this machine or your AWS project makes something impossible, the change is listed under "Changes".

**Your decisions:** solo with full scope; AWS GPU from Day 1; you'll record the 2D video; AWS profile `avatar-system`; `aws-mcp` keeps both accounts; stay on the Free plan for now; high AWS guidance.

**The biggest open risk:** the Free plan may not allow g6 GPUs, and I can't test that until you log in. Step 0 tests it first. If it's blocked, the live loop runs on hosted APIs (the PDF's own fallback), 2D lip-sync waits, and the upgrade decision comes back to you.

**v1.0 is not the Pack's MVP.** It's a free pilot build. The list under "Not met by Day 5" is what stands between v1.0 and paying customers.

## What I found

| Area | State | Effect |
|---|---|---|
| Laptop | i7-6600U (2 cores), Intel HD 520, 8 GB RAM, no NVIDIA GPU, no Docker | Below the PDF's asset workstation; heavy Blender work moves to AWS |
| Blender | 5.1.2, no add-ons | Install 5.2 LTS as a portable copy next to it |
| Python | 3.15 default, 3.12.10 also installed | Pin 3.12 with `uv`; ML packages may lack 3.15 builds |
| Other tools | Node 24, pnpm, git-lfs, ffmpeg, AWS CLI 2.38.1 | Ready |
| GitHub | Logged in as `AaronFrancis05` | Ready |
| Vercel | Connected, team `taremwa-aaron-francis-projects` | Ready |
| Supabase | Connector still failing | **You need to reconnect it** |
| AWS project | Golden Hour Code, `760660184030`, `eu-north-1`, Free plan, $100 credits, 182 days | `avatar-system` profile not created yet (Step 0) |
| Older AWS account | `default` and `remwa` profiles are account `355103369250` | Must not be used for this build |
| Your documents | Pack and `preview_sign_motion.py` are in this chat only, not in the folder | Saved to the repo before the session restart |
| Research Document | Not received | I use my own model picks unless you add it |

## Step 0: AWS setup (first, before any build work)

Follows AWS's setup file. `aws login` and the wizard need you, and you may have to run those two in your own terminal.

1. Skip the CLI installer: 2.38.1 already has `aws configure agent-toolkit`.
2. `aws configure set region eu-north-1 --profile avatar-system`
3. `aws login --region eu-north-1 --profile avatar-system` (**you sign in**). Credentials last 12 hours and renew for 90 days without the browser.
4. `aws sts get-caller-identity --profile avatar-system`. **Must show `760660184030`, otherwise stop.**
5. `aws configure agent-toolkit --yes --region us-east-1 --profile avatar-system` (**you answer the wizard**). `us-east-1` is correct here: the Toolkit only runs there, and this creates no project resources.
6. Set `AWS_MCP_PROXY_PROFILES` to `avatar-system remwa` in the `aws-mcp` entry, changing nothing else. If the wizard rewrites the entry, I reapply this.
7. `aws agent-toolkit list-available-skills --region us-east-1 --profile avatar-system`
8. Add AWS's starter rules to a new `CLAUDE.md` between the `BEGIN/END AWS Agent Toolkit rules` markers, with `help_level: HIGH` saved.
9. **Before the restart AWS's setup ends with**, save everything that exists only in this chat:
   - this plan to `docs/build-plan.md`
   - every FR, NFR, UC and FT item to `docs/requirements-trace.md`, each with its v1.0 status
   - the session states, data rules and API contract to `docs/architecture.md`
   - `preview_sign_motion.py` to `avatar-assets/scripts/blender/`, unchanged
   - key facts to memory

**Then check the GPU path, read-only and free:**
- `aws freetier get-account-plan-state`
- Confirm `g6.xlarge` is offered in `eu-north-1`.
- Read the G-family On-Demand quota (`L-DB2E81BA`).
- `run-instances --dry-run` with `g6.xlarge`, to see whether policy blocks it.

**Then, if not blocked:** create budget alarms at $25, $50 and $75, and request 8 vCPUs of On-Demand G quota. Quota approval can take time and may be refused on a new project.

**Keeping two accounts safe:** because `aws-mcp` sees both accounts, every AWS command names `--profile avatar-system`, and I check the account ID before creating anything.

## Architecture

Five layers plus the offline Blender pipeline, as in the PDF. The PDF only lays out `avatar-assets/`, so I'm adding a monorepo around it. That folder keeps its exact layout, so every prompt path in the library stays valid.

```
AVATAR SYSTEM/
  docs/            architecture.md, requirements-trace.md, adr/, runbook.md, feasibility/, source/
  avatar-assets/   exact PDF layout: assets/ scripts/blender/ specs/ prompts/ renders/ web/player/
  apps/web/        Next.js on Vercel: public site, dashboard, playground, consent pages, /api/v1
  apps/widget/     embeddable widget: one script tag, shadow DOM
  packages/
    protocol/      shared event types (viseme, state, gesture, latency)
    web-sdk/       session and LiveKit connection for browsers
    livekit-plugin/  Python plugin for LiveKit Agents developers
  services/
    agent/         live conversation worker, Python 3.12
    lipsync/       2D lip-sync worker on the GPU
    batch/         script-to-video worker: render, captions, C2PA, S3
  supabase/        migrations, row-level security, seed data
  infra/           AWS CDK (TypeScript)
  tools/gatebot/   headless client that plays recorded audio and measures the gates
```

**Live conversation path** (media never touches the API, as in the Pack's deployment view):

```
Browser (web-sdk + player)
   |  WebRTC audio, plus data channel for visemes, state and captions
LiveKit Cloud
   |
services/agent on g6.xlarge:  VAD and turn detection > ASR > LLM > TTS > viseme timeline
   |                                                                 |
   |  3D mode: audio + visemes to the browser, which renders on-device
   |  2D mode: audio to services/lipsync, which publishes a video track
```

| Part | Choice | Why |
|---|---|---|
| Media | LiveKit Cloud, Build tier | PDF's choice; the free tier covers the gate tests (verify limits at signup) |
| Speech recognition | `faster-whisper` on the L4; Sunbird for Luganda and Swahili | `ASR_PROVIDER` switch uses hosted speech through LiveKit Inference until the GPU is available |
| LLM | Any of Groq, Gemini, Claude or Grok, chosen by `LLM_CHAIN` and set per persona; later entries in the chain are fallbacks | Aaron's call on 2026-11-06: no lock-in to one vendor. Customers can still use their own OpenAI-compatible endpoint |
| English TTS | Self-hosted Kokoro-82M (Apache-2.0) on the L4 | Fits A6 and the cost target, and exposes word timing. `TTS_PROVIDER` uses LiveKit Inference until the GPU is available |
| Luganda, Swahili TTS | Sunbird, one sentence at a time | No streaming API, so sentences are synthesised ahead of playback |
| 2D lip-sync | MuseTalk 1.5, unless your research doc chose another | Real-time on a V100; L4 speed unmeasured; weights licence unclear |
| REST API | Next.js routes on Vercel, OpenAPI from Zod schemas | One deploy, no extra server |
| Data | Supabase: Postgres, auth, pgvector, Stockholm | Row-level security per organisation, close to the GPU |
| Likeness files | S3 per-organisation prefixes; consent vault bucket with its own KMS key | SRS section 6 and NFR-SEC-02 |
| Long jobs | SQS queue to a batch instance | Vercel handles requests only |
| GPU workers | Native services on the NVIDIA deep-learning AMI | No Docker on the laptop, and the AMI ships drivers and CUDA |
| Cost guard | Nightly EventBridge stop, workers stop when idle, budget alarms | A forgotten instance burns about a fifth of your credits per day |

Each model stage (ASR, LLM, TTS, renderer) sits behind one interface, as NFR-MNT-01 requires, which is what makes those fallback switches possible.

**Taken directly from the Pack:**
- **Session states:** Requested, Provisioning, Waiting for client, Active (Listening, Thinking, Speaking), Recovering, Ending, Ended, Failed. Billing runs only while Active. No GPU in 30 s means Failed; no client join in 60 s means Ending.
- **Data:** the 11 core entities plus ApiKey, Tool, Transcript, SignClip and AuditEvent. ConsentRecord is the root of trust, and stock avatars point at a platform-owned record.
- **Retention jobs:** raw training media 30 days, transcripts 30 days, video 90 days, sessions 1 year, audit 3 years. Audit rows are append-only, enforced by database trigger.
- **API:** bearer keys, test and live per project, shown once. Client tokens are short-lived. Webhooks are HMAC-signed: `avatar.ready`, `video.completed`, `session.ended`, `consent.revoked`.
- **Billing:** warn at 20%, stop at zero. Batch credits are reserved at queue time, charged on delivery and refunded on failure.

**Guards enforced in code, not left to policy:**
- A sign clip can't reach `released` without two Deaf reviewer approvals scoring 4 or more.
- Avatars of people outside your team stay off behind `ALLOW_EXTERNAL_SUBJECTS=false`.
- Payments stay in test mode.
- Only QA-passed, licensed assets can be picked.
- Customer LLM endpoints and tool URLs can't reach private network addresses (SSRF block).

## Changes from the Development Plan

| PDF says | What I'll do | Why |
|---|---|---|
| Region `eu-west-1` | `eu-north-1` only | Your project can't create resources in other Regions |
| Batch on Spot, request Spot quota | **On-demand**, stops itself when idle; On-Demand quota only | Spot and `CreateFleet` are denied on both the Free and Paid plans |
| $200 credits, alarms at $50/$100/$150 | $100 credits, alarms at $25/$50/$75 | That's what your project has. Budget about 65 GPU hours, roughly $55 to $65 at nearby EU prices (Stockholm's rate unconfirmed) |
| RTX workstation or remote desktop | Blender MCP on the laptop for authoring; renders and cloth bakes run headless on the GPU instance | Same scripts on both, and the MCP socket stays on localhost |
| GPU work on AWS | **Modal** (workspace `aarontaremwa8` since 2026-11-15, `voxsign3` before; L40S) for the Blender rig check now, and for the 2D lip-sync step while the AWS GPU quota is 0. The live loop stays on AWS with hosted APIs as the fallback | Aaron's call on 2026-11-13. The laptop has no usable GPU and the quota request is still open. Measured on AV-01: rig check 714 s on the laptop, 121 s on Modal (231 s with start-up and transfer), all 1,565 values in `rig_check.json` identical. Aaron is the only subject and agreed on 2026-11-13 to his own video being processed on Modal, in place of a signed note; anyone else's footage still needs written consent first |
| Blender 5.2 LTS | Blender 5.1.2 for hands-on work | Aaron's call on 2026-11-06. Add-on already works there, and the export scripts passed on both versions |
| 70-bone rig | MPFB `game_engine` rig as shipped: 53 bones, 15 per hand, no face bones | Aaron's call on 2026-11-07. The face runs on shape keys, and hands meet the signing need. On 2026-11-15 two forearm twist bones were added (55 bones): motion data puts the forearm's roll on the hand, which pinched the wrist to 0.71 of its girth. Revert to a 70-bone rig if motion, signing or retargeting needs it; bone names freeze at release, so decide before then |
| Avatar LOD2 under 10,000 triangles | LOD2 limit is 15,000 (`conventions.LOD_TRI_BUDGET`); AV-01 exports at 13,174 | Aaron's call on 2026-11-16 after looking at the three LODs in the player. At 10,000 the shirt and trousers had about 160 triangles each and tore at the shoulders; they and the hair now keep LOD1's detail. Not measured on a phone yet; lower it again if the phone fps at Gate P1 needs it |
| ARKit-52 is the hardest asset; reduced set in 5 days | Try MPFB's `faceunits01` (52 ARKit keys, measured 2026-11-07; all names match) and `visemes02` (15 visemes) first; hand-built reduced set is the fallback | May remove the plan's top risk. Pack licence must be confirmed first |
| QA requires all 52 shapes, but the 5-day plan ships fewer | Add a `face.arkit_set` spec field; QA checks the declared set | Otherwise QA fails by design |
| Visemes named `aa`, `ih` and so on | Map from MPFB's `viseme_*` names in `conventions.py` | Keeps one runtime standard |
| Same lip-sync path for all languages | Luganda and Swahili visemes come from the text, spread across the audio length | Sunbird gives no timing; both languages spell close to how they sound |
| Several prompts and features have no day | A6, M5, C7, C8 on Day 2; M4, RAG and tools on Day 3; B5 on Day 4; B1 on Day 5 | They're needed by items that are scheduled |
| C2 renders with Daniel on Day 2 | Amara on Day 2, Daniel on Day 3 | Daniel doesn't exist until Day 3 |
| Wireframes show SC-03 "Science lab" | Interview room | The scene spec wins over sample wireframe text |
| GitHub-to-AWS deployment implied | CI stays AWS-free; releases go to S3 from a logged-in session | The project policy denies `iam:*Provider*`, which blocks GitHub OIDC |
| CI uses Git LFS | CI rebuilds from scripts without pulling LFS | Avoids GitHub's LFS bandwidth limits |
| Live agent on a `g6.xlarge` GPU instance | Agent on LiveKit Cloud agent hosting (free plan); English speech through LiveKit Inference, Luganda and Swahili through Sunbird's API; GPUs only per job on Modal; pilot on free plans (ADR 0003) | No budget for an always-on GPU. Self-hosted Luganda and Swahili speech measured fast (0.34 s to first audio) but costs about $1,638 a month always on and needs Sunbird's permission; until then those replies take 13 to 49 s |
| PH3 spring bones for live secondary motion; M2 listening clips played at fixed points | Live secondary motion comes from damped springs on chest, neck and head in the player (`ConversationMotion`, `web/player/src/conversation.ts`). The M2 clips MO-LIS-01 to 06 are keyframed in Blender as the plan says, but the player chooses when they play from the conversation: mm-hm or a nod on the caller's pause, a slow nod or the tilt while they talk on, the glance when the agent starts thinking, the smile when it hands the turn back. Spring bones wait for an avatar with loose hair or cloth | Fixed timing cannot follow when the caller pauses. Amara has no hair bones and fitted clothes (`spring_chains: []`), so PH3 would barely show on her. Aaron left the springs to the lead engineer on 2026-12-03 and chose authored clips on live timing on 2026-12-08 |
| Payment provider and SMS not named | Built-in test-mode provider behind an interface; consent links by email through Resend, SMS adapter ready | No extra account needed; mobile money can plug in later |

## Changes from the Requirements Pack

| Pack says | What I'll do | Why |
|---|---|---|
| Session control over WebSocket | LiveKit data channel and RPC for clients, REST for servers | Vercel functions can't hold a WebSocket. Same operations: send text, interrupt, change settings, events |
| End of turn by a model, not a timer (FR-RTS-04) | LiveKit's model for English; voice-activity detection with a patience setting for Luganda and Swahili | LiveKit's model doesn't list either language. **FR-RTS-04 isn't met for those two.** This is FT-10's own fallback |
| W6: drop to 3D under about 300 kbps | Fall back below 1.5 Mbit/s for 5 s | SRS says 2D needs about 1.5 Mbit/s; 300 kbit/s is the floor for 3D, so W6's number leaves 2D running on a link too slow for it |
| Stock voices, one female and one male per language | Whatever Sunbird offers; checked against its live voice list | Older docs show one Luganda and one Swahili voice, which may leave FR-VOC-01 short |
| Hosted LLM as an open model on the GPU | Hosted Groq, Gemini, Claude or Grok API | One 22 GiB L4 can't hold a good LLM alongside ASR, TTS and lip-sync |
| Kubernetes, two regions, 100 sessions, 10 s recovery | One warm worker, one Region, a session cap | Budget. Over the cap, sessions fail cleanly at the 30 s limit |
| OpenTelemetry, Prometheus, Grafana | Per-stage metrics in Postgres, shown in the dashboard, plus CloudWatch | Meets FR-ADM-01 and NFR-OBS-01 with less to run |
| Not in the Development Plan: abuse report form (FR-SAF-05), recording (FR-RTS-09), revocation identity code and deletion certificate (UC-11), operator screen | Added to Day 5 | All Must items. Recording is the first thing cut if time runs out |

**`preview_sign_motion.py`:** I read it and it's sound. It goes in unchanged except for the path in its usage notes, plus one small addition so it can use `CAM_sign` on SC-04 instead of its own camera.

## Build order

I work through the tracks in sequence and **stop at each gate** with measured numbers, because each gate is your go/no-go. If a gate fails, the PDF's cut list applies and the date holds.

**Foundation:** git repo, monorepo, ADRs, one-page result template for each feasibility test, and the CDK stack (S3 buckets, KMS key, SQS, IAM role, GPU launch template, nightly stop).

**Prototype 1 (Days 1-2), one avatar talking live**
1. Install Blender 5.2 LTS, MPFB 2 and its face packs, the VRM add-on and Blender MCP. Run S1 to S3.
2. Agent worker: voice-only conversation over LiveKit, latency logged per stage.
3. Amara: A1 to A9. Scenes C1, C7, C8, C2. Motion M1, M5.
4. Web player (B4) and demo page, connected to the live session.
5. 2D lip-sync using your video.
6. **Gate P1:** 50 scripted conversations, median reply under 1.5 s, 30 fps on a low-end phone, cost per minute measured. I also report against the Pack's stricter 1.0 s median and 1.5 s p95, plus FT-02 fps and A/V offset, and FR-VOC-03 first audio.

**Prototype 2 (Days 3-4), platform alpha**
1. Supabase schema with row-level security, REST API, client tokens, webhooks.
2. Luganda and Swahili voices, basic code-switching, captions, listening behaviour.
3. Consent page, dashboard v0, playground, RAG and tool calls, usage metering.
4. Daniel, SC-02, SC-03, M2, M4.
5. Batch video with C2PA (B5), cloth bake, spring bones, five gestures (PH1 to PH3, M3).
6. SC-04, sign preview on sample data (M6), widget, web SDK, LiveKit plugin, asset QA in CI (B2).
7. **Gate P2:** create persona, talk live, render a video, preview a sign clip, all end to end.

**Production v1.0 (Day 5), pilot-ready**
1. Moderation (the six FR-SAF-01 categories, with a safe fallback line), AI disclosure, audit log, revocation, abuse form.
2. Metering, free-tier limits (30 live and 5 video minutes), test-mode credits, usage page.
3. Sign review console, asset library, operator screen, thumbnails (B1), 2D-to-3D fallback.
4. Public pages, status page, API docs, runbook, retention jobs, session recording.
5. Deploy to Vercel, Supabase, AWS and LiveKit.
6. **Gate v1.0:** deployed, smoke tests pass, budget alarms confirmed.

**Asking first:** creating the Supabase project and Vercel project, deploying, and each first GPU launch all cost or publish something, so I'll confirm before the first of each. The GitHub repo will be private.

## Not met by Day 5

Each stays marked as open in `docs/requirements-trace.md`:

- **Blocks real people's avatars:** FR-CNS-02 liveness and face/voice match, FT-09 red-team, lawyer review, PDPO registration, DPIA.
- **Features:** FR-AVT-02 photo avatars, FR-AVT-03 video twins, FR-VOC-02 voice cloning, Pipecat plugin, four of the seven languages, card payments, invisible watermark.
- **Proof that needs people or money:** FT-01 at 500 sessions across four cities, FT-06 native rating panels, FT-07 ASR test sets, FT-08 scale to 100 sessions, FT-10 user trials.
- **Data transfer:** hosted LLM and Sunbird calls send transcripts outside the EU, so NFR-PRV-03 needs legal review. Each vendor in `LLM_CHAIN` counts separately. Batch video scripts also go to Groq (`openai/gpt-oss-20b`) for content screening (FR-SAF-01).

## What I need from you

| When | What |
|---|---|
| **Now** | Run `aws login` and the Toolkit wizard when I prompt you |
| **Now** | Reconnect Supabase in your claude.ai connector settings |
| **Now** | Copy the Pack PDFs, the Development Plan, and the Research Document if you have it, into `docs/source/` |
| Day 1 | LiveKit Cloud URL, key and secret; at least one LLM key (Groq, Google, Anthropic or xAI). Put them in `.env.local`, never in chat |
| Day 1 | Click Connect in the Blender MCP panel once Blender is open |
| Day 1, if GPU blocked | A decision on upgrading to Paid |
| Day 2 | Your 2-minute video and a signed consent note (I'll give you a recording guide) |
| Day 2 | A low-end Android phone for the fps test |
| Day 3 | Sunbird API token; Resend API key; Google OAuth client for sign-in (optional, email works without it) |
| Day 4 | SMPL-X template `.blend`, which needs your own registration and non-commercial licence. Without it, M6 can't run, even in `--demo` mode |

## Risks

- **Credits are tight.** If they run out, the Free plan needs an upgrade to continue, which would stop the live worker. Doing AWS's listed activities (such as setting up a budget) can add up to $100 more.
- **GPU quota may be refused** on a new Free plan project. The hosted-API switches keep the live loop working, but 2D lip-sync stays blocked until there's a GPU.
- **One L4 now carries ASR, TTS and lip-sync.** It should fit in 22 GiB but it's unmeasured, and I'd expect one live 2D session per GPU.
- **The 8 GB laptop may struggle** running Blender and VS Code together. Fallback: run everything headless on the GPU instance.
- **MuseTalk may not hit real-time on an L4**, and NFR-PERF-02 asks for 512×512. I'll measure it on Day 2. Its weights licence must be checked before customer use, because SRS 2.4 allows only commercially licensed models.
- **Kokoro's first-audio time is unmeasured** against the 200 ms target, and its timing data may need a small custom adapter. Cartesia is the fallback.
- **Latency from Uganda.** Stockholm is far from Kampala, and NFR-PERF-01 only covers users within 100 ms of a GPU region. I'll report Kampala separately, as FT-01 asks.
- **Five days is tight for one person.** The code can move quickly, but your phone tests and visual judgement are the pace-setters.
- **Later:** Rekognition isn't available in `eu-north-1`, so automated face matching needs another service.

## Verification

- **Code:** Vitest and pytest on every change; a two-organisation test proving row-level security blocks cross-tenant reads; `get_advisors` after each Supabase migration.
- **Assets:** `check_asset.py` and the glTF validator on every export, plus contact sheets for you to review by eye.
- **Gate P1:** `tools/gatebot` runs 50 conversations and prints median and p95 reply time per stage; you confirm phone fps; cost per minute comes from instance hours.
- **Gate P2:** Playwright runs each demo flow against a real session.
- **Gate v1.0:** a smoke script against the deployed URLs; a revocation test proving derived files are gone and live sessions end; C2PA verified with an independent tool; an alarm check.
- **Records:** each feasibility test run gets the Pack's one-page result, and `docs/requirements-trace.md` is updated at every gate.
- I report real numbers, including failures, at every gate.

## Sources

- AWS: [setup file](https://raw.githubusercontent.com/aws/agent-toolkit-for-aws/refs/heads/main/setup-instructions/setup.md), [starter rules](https://raw.githubusercontent.com/aws/agent-toolkit-for-aws/refs/heads/main/rules/aws-starter-rules.md), [project SCPs](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html), [supported services](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html), [Free Tier FAQ](https://aws.amazon.com/free/free-tier-faqs/), [G6 Regions](https://aws.amazon.com/about-aws/whats-new/2024/10/amazon-ec2-g6-instances-additional-regions), [g6.xlarge in Frankfurt](https://www.doit.com/compute/spot/eu-central-1/g6.xlarge)
- MPFB: [2.0.15 release](https://static.makehumancommunity.org/mpfb/releases/release_2015.html), [lip sync docs](https://static.makehumancommunity.org/mpfb/docs/lipsync.html)
- Sunbird: [text to speech](https://docs.sunbird.ai/api-reference/speech/text-to-speech.md), [voices](https://docs.sunbird.ai/api-reference/speech/list-voices.md), [speaker IDs](https://salt.sunbird.ai/tutorials/10-tts-spark-models/)
- MuseTalk: [GitHub](https://github.com/TMElyralab/MuseTalk), [model card](https://huggingface.co/TMElyralab/MuseTalk/blob/main/README.md)
- Kokoro: [LiveKit Kokoro docs](https://docs.livekit.io/agents/models/tts/kokoro.md), [Kokoro-FastAPI template](https://docs.dokploy.com/docs/templates/kokoro-tts), [DeepInfra model page](https://deepinfra.com/hexgrad/Kokoro-82M)
- LiveKit: [text and transcriptions](https://docs.livekit.io/agents/multimodality/text/), [turn detector](https://docs.livekit.io/agents/logic/turns/turn-detector.md), [turn detector languages](https://pypi.org/project/livekit-plugins-turn-detector/1.5.0rc1/), [pricing](https://livekit.io/pricing)
