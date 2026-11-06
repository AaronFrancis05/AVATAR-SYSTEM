# Architecture

Five layers plus an offline Blender pipeline. `docs/build-plan.md` records every choice and every change from the Development Plan and the Requirements Pack; this page is the working reference.

## Live path

Media never touches the API. Clients send audio only to LiveKit, which relays to the GPU worker.

```
Browser (web-sdk + player)
   |  WebRTC audio; data channel for visemes, state, captions
LiveKit Cloud
   |
services/agent on g6.xlarge: VAD/turn detection > ASR > LLM > TTS > viseme timeline
   |-- 3D mode: audio + visemes to the browser, which renders on-device
   |-- 2D mode: audio to services/lipsync, which publishes a video track
```

Turn latency runs from the end-of-turn event to the first avatar audio and frame at the client. All stages stream: TTS starts on the LLM's first sentence, the renderer on the first audio chunk. Each stage (ASR, LLM, TTS, renderer) sits behind one interface (NFR-MNT-01), selected by `ASR_PROVIDER`, `TTS_PROVIDER`, `LLM_CHAIN` and persona settings.

## Session states

Requested, Provisioning, Waiting for client, Active (Listening, Thinking, Speaking), Recovering, Ending, Ended, Failed.

- Billing runs only while Active.
- No GPU within 30 s: Failed. No client join within 60 s: Ending.
- "Stop" covers user left, end API, max length and idle timeout (FR-RTS-10).
- A webhook fires on entering Ended or Failed.

## Data

Core entities: Organisation, User, AvatarSubject, ConsentRecord, TrainingMedia, Avatar, Voice, Persona, KnowledgeDocument, Session, VideoJob. Also ApiKey, Tool, Transcript, SignClip, AuditEvent.

- ConsentRecord is the root of trust. Stock avatars point at a platform-owned record. Revoking cascades to every Persona, Session and VideoJob.
- Every entity except AvatarSubject carries `org_id`, with row-level security per organisation.
- AuditEvent is append-only, enforced by a database trigger.

| Data | Retention |
|---|---|
| Raw training media | 30 days after avatar ready |
| Transcripts and recordings | 30 days default, customer-set |
| Video outputs | 90 days default, customer-set |
| Sessions | 1 year |
| Audit events | 3 years |
| Consent records | Consent life + 3 years |

## API

- REST v1 on Next.js routes, OpenAPI generated from Zod schemas. Bearer keys, test and live per project, shown once. Client tokens are short-lived; browsers never hold API keys.
- Session control runs over the LiveKit data channel and RPC, with REST for servers, because Vercel functions cannot hold a WebSocket. Operations: send text, interrupt, change settings, events.
- Webhooks are HMAC-signed: `avatar.ready`, `video.completed`, `session.ended`, `consent.revoked`.
- Credits: warn at 20%, stop at zero. Batch credits are reserved at queue time, charged on delivery, refunded on failure.

## Guards enforced in code

- A sign clip cannot reach `released` without two Deaf reviewer approvals scoring 4 or more.
- `ALLOW_EXTERNAL_SUBJECTS=false` blocks avatars of people outside the team.
- Payments stay in test mode. Only QA-passed, licensed assets can be picked.
- Customer LLM endpoints and tool URLs cannot reach private network addresses.

## Blender pipeline

Offline only; nothing runs during a customer session. Scripts in `avatar-assets/scripts/blender/` are the source of truth. `tools/blender/send.py` runs code in the open Blender through the Blender Lab MCP add-on on `localhost:9876`; the same scripts run headless on the GPU instance.
