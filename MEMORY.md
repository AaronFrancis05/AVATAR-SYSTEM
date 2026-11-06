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

## Accounts

| Service | Detail |
|---|---|
| AWS | Profile `avatar-system`, account `760660184030`, `eu-north-1`, Free plan, $100 credits until 2027-05-06 |
| AWS, do not use | Profiles `default` and `remwa` are account `355103369250` |
| GitHub | `AaronFrancis05`; the repo will be private, no remote yet |
| Vercel | Team `taremwa-aaron-francis-projects` |
| Supabase | Org "Land"; project not created yet |

## Things that are easy to forget

- The budget resets on 1 January. See `docs/runbook.md`.
- GPU quota request `fdf263f8421b4c2bae7aa16510646b0772oEn8Il` was filed on 2026-11-06 for 8 vCPUs.
- Portable Blender 5.2.3 is at `C:\Users\ARON\tools\blender-5.2.3-windows-x64`. Aaron's installed 5.1.2 has the MCP add-on.
- `ktx` is not installed, so exports use meshopt only until it is.
- Rekognition is not available in `eu-north-1`.
- SMPL-X is non-commercial: internal previews only, and the template `.blend` needs Aaron's own registration.
