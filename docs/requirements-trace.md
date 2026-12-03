# Requirements trace

Status of every requirement for the v1.0 pilot build. Updated at each gate.

Priorities were read from a multi-column PDF table whose text extraction is jumbled, so check `docs/source/02 SRS - Avatar Platform.pdf` before relying on one. Summaries are shortened; the SRS wording governs.

**v1.0 is a free pilot build, not the Pack's MVP.** Every "NOT MET" stands between v1.0 and paying customers.

## Functional

| ID | Pri | Requirement | v1.0 status |
|---|---|---|---|
| FR-AUTH-01 | M | Sign-up with email or Google, verified first | Built, not yet met live (2026-11-20): email and password, email link, Google and GitHub, confirmation required before an organisation can be made, optional authenticator-app MFA required for owners and admins; unit, DB and browser checks pass; waits on the Supabase settings, migration and OAuth clients (PLAN.md) |
| FR-AUTH-02 | M | Test and live keys, shown once, revocable | Partial: keys are `av_test_` or `av_live_` with 192 random bits, stored as SHA-256 only, refused once revoked (live tests); issuing, revoking and rotating from the dashboard is still to build, and test and live keys see the same data |
| FR-AUTH-03 | M | Organisations and five roles | Planned D3 |
| FR-AUTH-04 | M | Short-lived client tokens | Met in the API: `POST /sessions` returns a LiveKit token for that one room, 10 minutes to join, no admin grant, carrying only the session and persona IDs (live tests decode it); browser SDK use comes with the dashboard and widget |
| FR-AUTH-05 | C | SSO | After Day 5 (Aaron, 2026-11-20: SAML needs the Supabase Pro plan, $25 a month; not now) |
| FR-AVT-01 | M | Stock avatar library | Planned D2-D3 (Amara, Daniel) |
| FR-AVT-02 | M | Instant avatar from one photo | NOT MET by Day 5 |
| FR-AVT-03 | M | Video twin from 2-5 min | NOT MET by Day 5 |
| FR-AVT-04 | M | Reject poor training media with a reason | NOT MET by Day 5 |
| FR-AVT-05 | M | Assets per render mode | Partial: stock avatars only |
| FR-AVT-06 | S | Background, framing, resolution | Partial: scenes and camera presets |
| FR-AVT-07 | M | Delete derived assets on revocation | Met for the pilot (2026-11-26): revocation withdraws every video made from the likeness and deletes its stored files and training media; live test deleted both files of a completed video. Cloned voices at a speech provider are deleted by hand from an emailed list (none exist yet) |
| FR-CNS-01 | M | Live consent video with random phrase | Planned D3 |
| FR-CNS-02 | M | Liveness and face/voice match | NOT MET: blocks real people's avatars |
| FR-CNS-03 | S | Protected public-figure list | After Day 5 |
| FR-CNS-04 | M | Revocation disables within 10 min | Met for the pilot (2026-11-26): `/revoke` with the subject's code; live test ended a running call 3 s after revoking and finished in 2 s with a deletion certificate; the every-minute sweep retries. Codes are issued by the consent capture flow (FR-CNS-02), not built yet |
| FR-CNS-05 | M | Consent records with audit trail | Planned D3 |
| FR-VOC-01 | M | Two stock voices per language | Partial: 3 languages; Sunbird's voice list decides |
| FR-VOC-02 | M | Voice cloning | NOT MET by Day 5 |
| FR-VOC-03 | M | First audio under 200 ms at p50 | Met at Gate P1 for TTS first audio: median 106 ms over 50 turns (Cartesia Sonic-3 through LiveKit Inference, sentence by sentence) |
| FR-VOC-04 | S | SSML-style controls | After Day 5 |
| FR-VOC-05 | S | Mixed-language text | Basic, D3 |
| FR-PER-01 | M | Define a persona | Partial: `/personas` create, list, get, update and disable, on own or stock avatars and voices; the worker does not read the persona yet (it keeps its fixed prompt) |
| FR-PER-02 | M | Knowledge base upload | Planned D3 |
| FR-PER-03 | M | Tools (JSON schema + URL) | Planned D3, with SSRF block |
| FR-PER-04 | C | Memory across sessions | After Day 5 |
| FR-RTS-01 | M | One API call starts a session within 3 s | Partial: the API call meets it. On the Vercel preview (arn1, 2026-11-19, 20 sessions, `test/remote.live.test.ts`), `POST /sessions` took 54 ms median and 106 ms p95 in the handler (`Server-Timing`), and 97 ms on the first call; 377 ms median end to end from the laptop. Not yet measured: the agent joining the room after the client connects |
| FR-RTS-02 | M | Stream ASR, LLM, TTS, rendering | Planned D1 |
| FR-RTS-03 | M | Stop within 300 ms on barge-in | Planned D1-D2 |
| FR-RTS-04 | M | End of turn by a model | Partial: English only; Luganda and Swahili use VAD (FT-10 fallback) |
| FR-RTS-05 | S | Idle and listening motion | Built 2026-12-03 (idle loops M1; live listening, thinking and speaking motion in `ConversationMotion`); not yet checked in a live call |
| FR-RTS-06 | M | 2D and 3D render modes | Planned D2 |
| FR-RTS-07 | S | Fall back 2D to 3D after 5 s | Planned D5 |
| FR-RTS-08 | M | Live captions and final transcript | Planned D3 |
| FR-RTS-09 | M | Recording with consent | Planned D5; first cut if short of time |
| FR-RTS-10 | M | Max length and idle timeout | Planned D3 |
| FR-RTS-11 | M | AI disclosure and persistent label | Met in the dashboard talk view (2026-11-26): greetings without "AI" open with a spoken disclosure that cannot be talked over (hosted call checked); "AI avatar, not a person" stays on screen and captions say "(AI)". The widget is not built; Luganda and Swahili lines need a native speaker |
| FR-RTS-12 | C | Camera and screen input | After Day 5 |
| FR-VID-01 | M | Render video from script or audio | Partial (2026-11-26): script to video live on Modal (English checked end to end, about 60 s for a 5 s video); uploaded audio not supported; Luganda and Swahili path untested |
| FR-VID-02 | M | Job status and webhook | Met (2026-11-26): `/videos` reports queued, rendering, completed or failed with a reason; `video.completed` fires on completion or failure (seen live); `GET /videos/{id}` gives 1-hour download and caption links |
| FR-VID-03 | M | Captions | Met (2026-11-26): every video has a subtitle track and a WebVTT file; captions burned into the picture are not offered |
| FR-VID-04 | S | 30-minute videos without drift | After Day 5 |
| FR-VID-05 | C | Studio editor | After Day 5 |
| FR-TRL-01 | C | Dubbing | After Day 5 |
| FR-TRL-02 | C | Edit translated transcript | After Day 5 |
| FR-SGN-01 | C | Text to sign motion | After Day 5; never generated by Claude |
| FR-SGN-02 | C | Render sign motion | Preview pipeline D4 on sample data |
| FR-SGN-03 | C | Deaf review gate | Enforced in code D5 (two approvals, score 4+) |
| FR-SGN-04 | C | Store reviewer corrections | After Day 5 |
| FR-SAF-01 | M | Screen six content categories | Met for the pilot (2026-11-26), Groq `gpt-oss-20b` on the free tier: video scripts are screened before any GPU starts (18/18 test cases; a live scam job blocked) and live replies are cut off when flagged (10/10 cases; a live call with a scam persona blocked both replies). Live replies go unscreened when Groq is rate-limited, about 3 to 4 calls at once |
| FR-SAF-02 | M | C2PA on every exported video | Met with a test certificate (2026-11-26): every video is signed as AI-made and validates; verifiers call the signer untrusted until a trust-list certificate is bought |
| FR-SAF-03 | S | Invisible watermark | After Day 5 |
| FR-SAF-04 | M | Log hashes per session and render | Partial (2026-11-26): every render is audited with account, avatar, consent record, script and MP4 hashes; video requests, screening verdicts, blocked live replies, abuse decisions and revocations are audited. A per-session input and output hash is not written yet |
| FR-SAF-05 | M | Abuse report and 48 h takedown | Met (2026-11-26): public `/report`, emailed alert and a 6-hour reminder, queue for platform admins; live test report taken down 3 minutes after it arrived |
| FR-BIL-01 | M | Metering | Planned D5 |
| FR-BIL-02 | M | Prepaid credits, warn 20%, stop at zero | Test mode only, D5; no card payments |
| FR-BIL-03 | S | Mobile money | After Day 5 |
| FR-DEV-01 | M | Web SDK and embed widget | Planned D4 |
| FR-DEV-02 | M | LiveKit and Pipecat plugins | Partial: LiveKit only |
| FR-DEV-03 | M | Playground | Planned D3 |
| FR-DEV-04 | M | OpenAPI and docs | Planned D3-D5 |
| FR-DEV-05 | C | Mobile SDKs, MCP server | After Day 5 |
| FR-ADM-01 | M | Per-session latency, cost, errors | Planned D3-D5 |
| FR-ADM-02 | C | Pronunciation scoring | After Day 5 |
| FR-ADM-03 | C | Interviewer scorecard | After Day 5 |
| FR-ADM-04 | C | Never output hire/reject | After Day 5 (with FR-ADM-03) |

## Non-functional

| ID | Pri | Requirement | v1.0 status |
|---|---|---|---|
| NFR-PERF-01 | M | p50 under 1.0 s, p95 under 1.5 s | NOT MET (Gate P1's own 1.5 s median met). Gate P1, 2026-11-17, 50 turns in one session from `eu-north-1`, hosted speech, live lip-sync on: median 1,314 ms, p95 1,960 ms (end of turn 353, transcription 245, LLM first token 124, TTS first audio 106). Before the VAD silence was cut from 0.55 to 0.35 s: 1,520 and 2,285 ms |
| NFR-PERF-02 | M | 25 fps at 512x512, under 1% dropped | Measure on L4 at Day 2 |
| NFR-PERF-03 | M | A/V offset within 45 ms | Partial (3D). Where a viseme timeline covers the moment, the mouth leads the sound by the browser's output latency, 40 to 42 ms in Chrome. A reply's first chunk arrives a median 54 ms late (worst 859 ms, 50 turns from `eu-north-1`), and the jaw follows the audio level until it does. 2D not measured |
| NFR-PERF-04 | S | Batch 720p within 2x duration | Measure D4 |
| NFR-PERF-05 | M | 3D 30 fps on low-end phone, under 150 kbit/s | Partial. iPhone 12 (not low-end): 52 to 60 fps on every LOD in Safari and Chrome (`?bench`, 2026-11-17). A low-end Android emulator (Android 13, 2 GB, software GPU) could not run on the 8 GB laptop: System UI stopped responding and Chrome closed. Low-end Android still to measure on a real phone; bitrate not measured |
| NFR-SCL-01 | M | 100 sessions, scale in 90 s | NOT MET: one warm worker, session cap |
| NFR-AVL-01 | M | 99.5% monthly API availability | Unproven in 5 days |
| NFR-AVL-02 | S | Recover a session within 10 s | NOT MET: single worker |
| NFR-COST-01 | M | 2D under $0.06/min, 3D under $0.02/min | 3D borderline: about $0.021 per conversation minute with one session per server, $0.020 with four or more (list prices, 2026-11-17: Nova-3 $0.0048/min, Sonic-3 $0.030 per minute of speech at a measured 39% agent share, Groq gpt-oss-120b about $0.002/min estimated, WebRTC $0.001, `c7i-flex.large` $0.09077/h). TTS is 56% of it; LiveKit's Scale plan ($0.0225/min) brings it to about $0.018. Plan fees and the free tiers left out. 2D not measured |
| NFR-QUAL-01 | M | Voice MOS 4.0+ | NOT MET: needs native panels |
| NFR-QUAL-02 | M | Lip-sync natural for 80% | NOT MET: needs native panels |
| NFR-QUAL-03 | M | WER targets | NOT MET: needs test sets |
| NFR-SEC-01 | M | Encryption in transit and at rest | Planned |
| NFR-SEC-02 | M | Likeness data isolated per customer | Planned: S3 prefixes, consent vault KMS key |
| NFR-SEC-03 | S | External pen test | NOT MET: after Day 5 |
| NFR-PRV-01 | M | Delete raw media after 30 days | Planned D5 retention job |
| NFR-PRV-02 | M | Access and deletion within 30 days | Manual via runbook |
| NFR-PRV-03 | M | Cross-border transfer only with consent | Needs legal review: LLM and Sunbird calls leave the EU; each vendor in `LLM_CHAIN` counts separately |
| NFR-CMP-01 | M | Machine-readable AI marking | Video: C2PA on every video (2026-11-26); audio marking open |
| NFR-CMP-02 | M | AI disclosure at session start | Met (2026-11-26): see FR-RTS-11 |
| NFR-ACC-01 | M | WCAG 2.2 AA | Planned; audit after Day 5 |
| NFR-ACC-02 | M | Live captions in every session | Planned D3 |
| NFR-OBS-01 | M | Per-stage metrics per session | Planned: Postgres and CloudWatch |
| NFR-MNT-01 | M | Every model stage behind one interface | LLM stage built (`services/agent`), Groq and Gemini called live with failover both ways; ASR, TTS, renderer planned D1 |

## Use cases

| Use case | v1.0 status |
|---|---|
| UC-01 Register and get keys | Planned D3 |
| UC-02 Instant photo avatar | Not in v1.0 |
| UC-03 Video twin with consent | Consent capture only |
| UC-04 Clone a voice | Not in v1.0 |
| UC-05 Configure a persona | Planned D3 |
| UC-06 Real-time conversation | Planned D1-D5 |
| UC-07 AI tutoring lesson | v1, not in v1.0 |
| UC-08 AI interview and scorecard | v1, not in v1.0 |
| UC-09 Generate video from script | Met for English scripts (2026-11-26): API to signed, captioned MP4 and webhook |
| UC-10 Reviewed sign video | Preview and review gate only |
| UC-11 Revoke consent | Met with a code and deletion certificate (2026-11-26); identity checks for a lost code go through the report form |
| UC-12 Dub a video | v1, not in v1.0 |

## Feasibility tests

| Test | v1.0 status |
|---|---|
| FT-01 Turn latency | Partial at Gate P1: 50 turns in one session (not 50 sessions), one region, median 1,314 ms, p95 1,960 ms; 500 sessions in four cities after Day 5 |
| FT-02 Live 2D quality | Partial at Gate P1 |
| FT-03 3D on low-end phones | Partial at Gate P1: iPhone 12 only; low-end Android carried to Prototype 2 (real phone, `?bench`; results post to `renders/bench/results.jsonl`) |
| FT-04 Cost per minute | Partial at Gate P1: worked out from list prices and one measured session (see NFR-COST-01), not billed usage across 100; sessions per server not measured |
| FT-05 Batch render | Partial D4 |
| FT-06 Voice and lip-sync quality | Not run: needs native panels |
| FT-07 ASR accuracy | Not run: needs test sets |
| FT-08 Scale and recovery | Not run |
| FT-09 Consent and provenance | C2PA and revocation timing checked live (2026-11-26); red-team after Day 5 |
| FT-10 Turn-taking | Not run: needs user trials |
| FT-11 Pronunciation scoring | v1 gate |
| FT-12 Sign comprehension | v2 gate, needs Deaf partners |
