# 3. Hosting: free plans for the pilot, paid plans on the first paying customer

Status: accepted, 2026-11-24.

The Development Plan put the agent on a `g6.xlarge` GPU instance. The project has no budget for always-on GPUs: Modal's $30 monthly credit, the AWS free plan's sign-up credits, and free plans elsewhere. So every part runs where it costs nothing at pilot size, and nothing runs all the time on a GPU.

## Where each part runs

| Part | Host | Region |
|---|---|---|
| Live 3D avatar | The caller's browser (three.js); files from the web host | On the device |
| Avatar files (`.glb`, `rig.json`, motion, about 1.6 MB per avatar) | Vercel, from `apps/web/public/avatars`; S3 and CloudFront before the widget ships | Stockholm |
| Web app, dashboard, REST API | Vercel, project `avatar-system-web` | Stockholm (`arn1`) |
| Live calls and the voice agent (`services/agent`) | LiveKit Cloud agent hosting, agent `CA_JwDkKeMukjGj` | Frankfurt (`eu-central`) |
| Luganda and Swahili speech | Sunbird AI API (free key) | Outside the EU |
| English speech | LiveKit Inference (Deepgram Nova-3, Cartesia Sonic-3) | Provider regions |
| Language model | Groq, then Gemini (`LLM_CHAIN`) | Outside the EU |
| Database, sign-in, consent records, webhook scheduler | Supabase, project `avatar-system` | Stockholm |
| Video renders and avatar builds | Modal, only while a job runs | EU for personal data |
| Finished videos | AWS S3 and CloudFront, project `760660184030` | Stockholm |
| Emails | Resend | Provider regions |
| Code | GitHub, avatar files in Git LFS | |

Sunbird and the language models receive transcripts outside the EU: NFR-PRV-03 legal review covers them.

## Why

- **The avatar costs nothing to draw.** 3D mode renders on the caller's device, so a live minute needs no render server. Only recorded videos use a GPU, and Modal bills those by the second.
- **Modal is not a file host.** Serving files from it means paying for a running container. It does GPU jobs only.
- **No always-on GPU.** Self-hosting Luganda and Swahili speech on Modal measured 0.34 s to first audio and 0.17 s to transcribe (`infra/modal/speech_trial_app.py`, 2026-11-24), against 13 to 49 s per reply on Sunbird's API. An always-on L40S in the EU costs about $1,638 a month (list price, 1.15x region charge), and the speech model takes 77 s to wake, so it cannot sleep between calls. It waits for Sunbird's permission to serve their voices (their `Sunbird/tts` dataset states no licence) and for money from credits, grants or customers. Until then it runs only for scheduled demos (about $2.25 an hour).
- **S3 and CloudFront for files other sites load.** The widget and web SDK will load avatars from customers' sites; CloudFront's free tier covers about 1 TB of delivery a month, and versioned paths let browsers cache for a year.

## When to pay

| Trigger | Change | Cost |
|---|---|---|
| A domain is shown publicly | Buy it; add it to Supabase Auth's redirect list first | About $10 to $15 a year |
| First paying customer | Vercel Pro (Hobby is non-commercial); Supabase Pro (daily backups, no pause) | $20 and $25 a month |
| More than 5 calls at once, or English past the free speech credits | LiveKit Ship, or run the agent on an AWS instance | $50 a month, or about $0.09 an hour while running |
| More than about 90 minutes of 3D video a month | Modal usage beyond the credit | About $0.31 per finished minute |
| Sunbird permission and money in hand | Self-hosted speech GPU | About $1,638 a month always on, or business hours only for about half |

Pilot total: $0 a month plus the domain. First paying customers: about $100 to $120 a month. Self-hosted fast Luganda and Swahili: $1,000 a month or more. Limits and checks are in `docs/runbook.md` under "Free plans".
