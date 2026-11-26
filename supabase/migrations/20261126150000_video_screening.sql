-- Script screening and an optional visible label for batch video (FR-SAF-01, FR-SAF-03, FR-SAF-04).
--
-- The renderer (infra/modal/video_app.py) screens each script on a CPU before any GPU starts and
-- stores the verdict in `screening`; it renders only a job whose verdict allows it. Only the service
-- role writes video_jobs (members can read), so a caller cannot set its own verdict.
--
-- Every video carries machine-readable AI marking in its C2PA manifest. `ai_label` adds a visible
-- "AI-generated" mark on request; it is off by default (Aaron's decision, 2026-11-26).

alter table public.video_jobs
  add column ai_label boolean not null default false,
  add column screening jsonb;

comment on column public.video_jobs.ai_label is 'Burn a visible AI-generated mark into the video';
comment on column public.video_jobs.screening is
  'Content screening verdict: {allowed, categories, reason, model, at}; null until screened';
