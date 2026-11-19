-- Core schema (Prototype 2 step 1; SRS section 6, docs/architecture.md "Data").
--
-- Every table except avatar_subjects carries org_id, with row-level security per organisation.
-- Servers (API routes, agent worker, render worker) use the service role, which bypasses RLS;
-- dashboard users read and write through RLS as `authenticated`.
--
-- Guards in the database, so no code path can skip them:
--   * an avatar or voice needs a verified, unexpired consent record (FR-AVT-02/03, FR-VOC-02);
--   * revoking consent disables every dependent avatar, voice and persona, ends live sessions
--     and cancels unfinished videos at once (FR-CNS-04, FR-AVT-07);
--   * audit_events is append-only (FR-CNS-05, FR-SAF-04);
--   * a sign clip cannot be released without two approvals scoring 4 or more from Deaf
--     reviewers (docs/architecture.md "Guards").

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------- organisations and members

create table public.organisations (
  id            uuid primary key default gen_random_uuid(),
  name          text not null check (length(name) between 1 and 200),
  country       text check (country ~ '^[A-Z]{2}$'),
  plan          text not null default 'free' check (plan in ('free', 'starter', 'pro', 'enterprise')),
  billing_email text,
  data_region   text not null default 'eu' check (data_region in ('eu', 'us')),
  -- The platform's own organisation owns stock avatars and voices and their consent records.
  is_platform   boolean not null default false,
  created_at    timestamptz not null default now()
);
create unique index organisations_one_platform on public.organisations (is_platform) where is_platform;

-- A dashboard user's role in one organisation (FR-AUTH-03). The person is auth.users.
create table public.members (
  org_id     uuid not null references public.organisations (id) on delete cascade,
  user_id    uuid not null references auth.users (id) on delete cascade,
  role       text not null check (role in ('owner', 'admin', 'developer', 'creator', 'viewer')),
  created_at timestamptz not null default now(),
  primary key (org_id, user_id)
);
create index members_user on public.members (user_id);

-- True when the signed-in user belongs to the organisation, with one of `roles` if given.
-- Security definer so the policies on members do not recurse into themselves.
create function public.is_member(org uuid, roles text[] default null)
returns boolean
language sql stable security definer set search_path = ''
as $$
  select exists (
    select 1 from public.members m
    where m.org_id = org and m.user_id = auth.uid()
      and (roles is null or m.role = any (roles))
  );
$$;

-- True for the platform's own organisation. Security definer: a policy that asked
-- organisations directly would only see the reader's own organisations (that table has RLS too),
-- so stock assets would vanish for everyone else.
create function public.is_platform_org(org uuid)
returns boolean
language sql stable security definer set search_path = ''
as $$ select exists (select 1 from public.organisations o where o.id = org and o.is_platform) $$;

-- Role sets used by the policies below.
create function public.writer_roles() returns text[] language sql immutable
as $$ select array['owner', 'admin', 'developer', 'creator'] $$;
create function public.admin_roles() returns text[] language sql immutable
as $$ select array['owner', 'admin'] $$;

-- ---------------------------------------------------------------- API keys (FR-AUTH-02)

-- Keys are shown once; only a SHA-256 hash is stored. `prefix` (first characters) lets the
-- dashboard show which key is which.
create table public.api_keys (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references public.organisations (id) on delete cascade,
  mode         text not null check (mode in ('test', 'live')),
  name         text not null default '',
  prefix       text not null check (length(prefix) between 6 and 16),
  key_hash     text not null unique check (key_hash ~ '^[0-9a-f]{64}$'),
  scopes       text[] not null default '{}',
  created_at   timestamptz not null default now(),
  last_used_at timestamptz,
  revoked_at   timestamptz
);
create index api_keys_org on public.api_keys (org_id);

-- ---------------------------------------------------------------- consent (FR-CNS-01 to 05)

-- The real person. No org_id: one subject can consent to several customers. Readable only
-- through a consent record of the reader's organisation.
create table public.avatar_subjects (
  id                    uuid primary key default gen_random_uuid(),
  name                  text not null,
  contact               text,
  revocation_token_hash text unique check (revocation_token_hash ~ '^[0-9a-f]{64}$'),
  created_at            timestamptz not null default now()
);

create table public.consent_records (
  id           uuid primary key default gen_random_uuid(),
  org_id       uuid not null references public.organisations (id) on delete restrict,
  subject_id   uuid not null references public.avatar_subjects (id) on delete restrict,
  purpose      text not null,
  scope        text[] not null check (scope <@ array['avatar', 'voice', 'video', 'live']),
  phrase       text,
  video_ref    text,
  match_scores jsonb,
  status       text not null default 'pending'
               check (status in ('pending', 'verified', 'rejected', 'revoked', 'expired')),
  expires_at   timestamptz,
  verified_at  timestamptz,
  revoked_at   timestamptz,
  created_at   timestamptz not null default now(),
  check ((status = 'verified') = (verified_at is not null) or status in ('revoked', 'expired')),
  check ((status = 'revoked') = (revoked_at is not null))
);
create index consent_records_org on public.consent_records (org_id);
create index consent_records_subject on public.consent_records (subject_id);

-- A consent record that may back new likeness assets right now.
create function public.consent_usable(consent uuid, need text)
returns boolean
language sql stable security definer set search_path = ''
as $$
  select exists (
    select 1 from public.consent_records c
    where c.id = consent and c.status = 'verified'
      and (c.expires_at is null or c.expires_at > now())
      and need = any (c.scope)
  );
$$;

-- ---------------------------------------------------------------- likeness assets

create table public.avatars (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references public.organisations (id) on delete cascade,
  name        text not null,
  type        text not null check (type in ('stock', 'photo', 'video_twin', '3d')),
  subject_id  uuid references public.avatar_subjects (id) on delete restrict,
  consent_id  uuid not null references public.consent_records (id) on delete restrict,
  assets      jsonb not null default '{}',
  status      text not null default 'pending'
              check (status in ('pending', 'processing', 'ready', 'failed', 'disabled')),
  created_at  timestamptz not null default now()
);
create index avatars_org on public.avatars (org_id);
create index avatars_consent on public.avatars (consent_id);

create table public.voices (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references public.organisations (id) on delete cascade,
  name           text not null,
  language       text not null check (language ~ '^[a-z]{2,3}$'),
  type           text not null check (type in ('stock', 'cloned')),
  provider       text not null,
  provider_voice text not null,
  subject_id     uuid references public.avatar_subjects (id) on delete restrict,
  consent_id     uuid not null references public.consent_records (id) on delete restrict,
  status         text not null default 'ready'
                 check (status in ('pending', 'processing', 'ready', 'failed', 'disabled')),
  created_at     timestamptz not null default now()
);
create index voices_org on public.voices (org_id);
create index voices_consent on public.voices (consent_id);

-- Training media for a twin: deleted 30 days after the avatar is ready (NFR-PRV-01).
create table public.training_media (
  id             uuid primary key default gen_random_uuid(),
  org_id         uuid not null references public.organisations (id) on delete cascade,
  avatar_id      uuid not null references public.avatars (id) on delete cascade,
  files          jsonb not null default '[]',
  quality_report jsonb,
  delete_after   timestamptz,
  created_at     timestamptz not null default now()
);
create index training_media_org on public.training_media (org_id);

-- New or re-enabled likeness assets need usable consent from the same organisation, or from the
-- platform for stock assets.
create function public.check_likeness_consent()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  need text := case tg_table_name when 'avatars' then 'avatar' else 'voice' end;
  consent_org uuid;
  consent_subject uuid;
  platform boolean;
begin
  if tg_op = 'UPDATE' and new.status = 'disabled' then
    return new;  -- disabling never needs consent
  end if;
  if tg_op = 'UPDATE' and new.consent_id = old.consent_id and old.status <> 'disabled' then
    return new;  -- same consent, already allowed
  end if;
  select c.org_id, c.subject_id, o.is_platform into consent_org, consent_subject, platform
  from public.consent_records c join public.organisations o on o.id = c.org_id
  where c.id = new.consent_id;
  if not public.consent_usable(new.consent_id, need) then
    raise exception 'consent % is not verified, has expired, or does not cover %', new.consent_id, need
      using errcode = 'check_violation';
  end if;
  if consent_org <> new.org_id and not platform then
    raise exception 'consent % belongs to another organisation', new.consent_id
      using errcode = 'check_violation';
  end if;
  if new.subject_id is not null and new.subject_id <> consent_subject then
    raise exception 'consent % is for a different subject', new.consent_id
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;

create trigger avatars_need_consent before insert or update of consent_id, status on public.avatars
  for each row execute function public.check_likeness_consent();
create trigger voices_need_consent before insert or update of consent_id, status on public.voices
  for each row execute function public.check_likeness_consent();

-- ---------------------------------------------------------------- personas (FR-PER-01 to 03)

create table public.personas (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references public.organisations (id) on delete cascade,
  name          text not null,
  avatar_id     uuid not null references public.avatars (id) on delete restrict,
  voice_id      uuid not null references public.voices (id) on delete restrict,
  language      text not null default 'en' check (language ~ '^[a-z]{2,3}$'),
  llm           jsonb not null default '{}',
  system_prompt text not null default '',
  greeting      text not null default '',
  status        text not null default 'active' check (status in ('active', 'disabled')),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index personas_org on public.personas (org_id);

-- A persona may only use a ready avatar and voice of its own organisation or the platform's.
create function public.check_persona_assets()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.status = 'disabled' then
    return new;
  end if;
  if not exists (select 1 from public.avatars a join public.organisations o on o.id = a.org_id
                 where a.id = new.avatar_id and a.status = 'ready'
                   and (a.org_id = new.org_id or o.is_platform)) then
    raise exception 'avatar % is not ready or not available to this organisation', new.avatar_id
      using errcode = 'check_violation';
  end if;
  if not exists (select 1 from public.voices v join public.organisations o on o.id = v.org_id
                 where v.id = new.voice_id and v.status = 'ready'
                   and (v.org_id = new.org_id or o.is_platform)) then
    raise exception 'voice % is not ready or not available to this organisation', new.voice_id
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;
create trigger personas_check_assets before insert or update of avatar_id, voice_id, status, org_id
  on public.personas for each row execute function public.check_persona_assets();

create table public.knowledge_documents (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references public.organisations (id) on delete cascade,
  persona_id uuid not null references public.personas (id) on delete cascade,
  source     text not null,
  file_ref   text,
  status     text not null default 'pending' check (status in ('pending', 'indexed', 'failed')),
  created_at timestamptz not null default now()
);
create index knowledge_documents_org on public.knowledge_documents (org_id);

-- Tools the LLM may call. HTTPS only; the call path also refuses private addresses
-- (docs/architecture.md "Guards"), which a URL check here cannot see.
create table public.tools (
  id          uuid primary key default gen_random_uuid(),
  org_id      uuid not null references public.organisations (id) on delete cascade,
  persona_id  uuid not null references public.personas (id) on delete cascade,
  name        text not null check (name ~ '^[a-zA-Z_][a-zA-Z0-9_]{0,63}$'),
  description text not null default '',
  json_schema jsonb not null,
  url         text not null check (url ~ '^https://'),
  created_at  timestamptz not null default now(),
  unique (persona_id, name)
);
create index tools_org on public.tools (org_id);

-- ---------------------------------------------------------------- sessions and output

create table public.sessions (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references public.organisations (id) on delete cascade,
  persona_id    uuid not null references public.personas (id) on delete restrict,
  region        text not null default 'eu' check (region in ('eu', 'us')),
  mode          text not null check (mode in ('3d', '2d', 'audio_to_video')),
  -- The state machine in docs/architecture.md; Active covers Listening, Thinking and Speaking.
  state         text not null default 'requested'
                check (state in ('requested', 'provisioning', 'waiting_for_client', 'active',
                                 'recovering', 'ending', 'ended', 'failed')),
  room          text,
  started_at    timestamptz,
  ended_at      timestamptz,
  end_reason    text,
  active_seconds numeric(12, 3) not null default 0,
  latency       jsonb,
  cost_usd      numeric(12, 6),
  end_user_ref  text,
  created_at    timestamptz not null default now()
);
create index sessions_org on public.sessions (org_id, created_at desc);

-- A session starts only on an active persona of the same organisation (a revoked consent
-- disables the persona, so no new session can use the likeness).
create function public.check_session_persona()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if not exists (select 1 from public.personas p
                 where p.id = new.persona_id and p.org_id = new.org_id and p.status = 'active') then
    raise exception 'persona % is not active in this organisation', new.persona_id
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;
create trigger sessions_check_persona before insert on public.sessions
  for each row execute function public.check_session_persona();

create table public.transcripts (
  session_id   uuid primary key references public.sessions (id) on delete cascade,
  org_id       uuid not null references public.organisations (id) on delete cascade,
  turns        jsonb not null default '[]',
  delete_after timestamptz not null default now() + interval '30 days'
);
create index transcripts_org on public.transcripts (org_id);

create table public.video_jobs (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references public.organisations (id) on delete cascade,
  persona_id    uuid references public.personas (id) on delete restrict,
  avatar_id     uuid references public.avatars (id) on delete restrict,
  script        text not null,
  status        text not null default 'queued'
                check (status in ('queued', 'rendering', 'completed', 'failed', 'cancelled')),
  output_ref    text,
  c2pa_manifest jsonb,
  delete_after  timestamptz,
  created_at    timestamptz not null default now(),
  check (persona_id is not null or avatar_id is not null)
);
create index video_jobs_org on public.video_jobs (org_id, created_at desc);

-- Metering (FR-BIL-01): one row per metered quantity.
create table public.usage_events (
  id           bigint generated always as identity primary key,
  org_id       uuid not null references public.organisations (id) on delete cascade,
  session_id   uuid references public.sessions (id) on delete set null,
  video_job_id uuid references public.video_jobs (id) on delete set null,
  kind         text not null check (kind in ('live_seconds_3d', 'live_seconds_2d', 'video_seconds',
                                             'llm_tokens_in', 'llm_tokens_out')),
  quantity     numeric(14, 3) not null check (quantity >= 0),
  at           timestamptz not null default now()
);
create index usage_events_org on public.usage_events (org_id, at desc);

-- ---------------------------------------------------------------- webhooks

-- Signing secrets are readable only by the service role (column privileges below).
create table public.webhook_endpoints (
  id         uuid primary key default gen_random_uuid(),
  org_id     uuid not null references public.organisations (id) on delete cascade,
  url        text not null check (url ~ '^https://'),
  events     text[] not null
             check (events <@ array['avatar.ready', 'video.completed', 'session.ended', 'consent.revoked']),
  secret     text not null default encode(gen_random_bytes(32), 'hex'),
  enabled    boolean not null default true,
  created_at timestamptz not null default now()
);
create index webhook_endpoints_org on public.webhook_endpoints (org_id);

create table public.webhook_deliveries (
  id              bigint generated always as identity primary key,
  org_id          uuid not null references public.organisations (id) on delete cascade,
  endpoint_id     uuid not null references public.webhook_endpoints (id) on delete cascade,
  event           text not null,
  payload         jsonb not null,
  status          text not null default 'pending' check (status in ('pending', 'delivered', 'failed')),
  attempts        int not null default 0,
  next_attempt_at timestamptz not null default now(),
  created_at      timestamptz not null default now()
);
create index webhook_deliveries_due on public.webhook_deliveries (next_attempt_at) where status = 'pending';

-- Queues one delivery per enabled endpoint of the organisation that listens for the event.
create function public.queue_webhook(org uuid, event_name text, body jsonb)
returns void
language sql security definer set search_path = ''
as $$
  insert into public.webhook_deliveries (org_id, endpoint_id, event, payload)
  select e.org_id, e.id, event_name, body
  from public.webhook_endpoints e
  where e.org_id = org and e.enabled and event_name = any (e.events);
$$;

create function public.session_ended_webhook()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.state in ('ended', 'failed') and old.state not in ('ended', 'failed') then
    perform public.queue_webhook(new.org_id, 'session.ended',
      jsonb_build_object('session_id', new.id, 'state', new.state, 'end_reason', new.end_reason,
                         'active_seconds', new.active_seconds));
  end if;
  return new;
end;
$$;
create trigger sessions_webhook after update of state on public.sessions
  for each row execute function public.session_ended_webhook();

-- ---------------------------------------------------------------- audit (append-only)

create table public.audit_events (
  id          bigint generated always as identity primary key,
  org_id      uuid references public.organisations (id) on delete set null,
  actor       text not null,
  action      text not null,
  object_type text not null,
  object_id   text,
  input_hash  text,
  output_hash text,
  details     jsonb not null default '{}',
  at          timestamptz not null default now()
);
create index audit_events_org on public.audit_events (org_id, at desc);

create function public.audit_append_only()
returns trigger
language plpgsql
as $$
begin
  raise exception 'audit_events is append-only' using errcode = 'insufficient_privilege';
end;
$$;
create trigger audit_events_no_update before update or delete on public.audit_events
  for each row execute function public.audit_append_only();
create trigger audit_events_no_truncate before truncate on public.audit_events
  for each statement execute function public.audit_append_only();

create function public.audit(org uuid, actor text, action text, object_type text, object_id text,
                             details jsonb default '{}')
returns void
language sql security definer set search_path = ''
as $$
  insert into public.audit_events (org_id, actor, action, object_type, object_id, details)
  values (org, actor, action, object_type, object_id, details);
$$;

-- Every consent change is audited, whoever makes it (FR-CNS-05).
create function public.audit_consent_change()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  perform public.audit(new.org_id, coalesce(auth.uid()::text, 'service'),
    lower(tg_op) || ':' || coalesce(old.status, '-') || '->' || new.status,
    'consent_record', new.id::text,
    jsonb_build_object('purpose', new.purpose, 'scope', new.scope, 'expires_at', new.expires_at));
  return new;
end;
$$;
create trigger consent_records_audit after insert or update on public.consent_records
  for each row execute function public.audit_consent_change();

-- ---------------------------------------------------------------- revocation cascade

-- Revoking consent disables everything built on it, at once (FR-CNS-04 asks within 10 minutes).
create function public.revoke_cascade()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  n_avatars int; n_voices int; n_personas int; n_sessions int; n_videos int;
begin
  if new.status <> 'revoked' or old.status = 'revoked' then
    return new;
  end if;
  update public.avatars set status = 'disabled' where consent_id = new.id and status <> 'disabled';
  get diagnostics n_avatars = row_count;
  update public.voices set status = 'disabled' where consent_id = new.id and status <> 'disabled';
  get diagnostics n_voices = row_count;
  update public.personas p set status = 'disabled', updated_at = now()
  where p.status <> 'disabled'
    and (p.avatar_id in (select id from public.avatars where consent_id = new.id)
      or p.voice_id in (select id from public.voices where consent_id = new.id));
  get diagnostics n_personas = row_count;
  update public.sessions s set state = 'ending', end_reason = 'consent_revoked'
  where s.state in ('requested', 'provisioning', 'waiting_for_client', 'active', 'recovering')
    and s.persona_id in (select id from public.personas p
                         where p.avatar_id in (select id from public.avatars where consent_id = new.id)
                            or p.voice_id in (select id from public.voices where consent_id = new.id));
  get diagnostics n_sessions = row_count;
  update public.video_jobs v set status = 'cancelled'
  where v.status in ('queued', 'rendering')
    and (v.avatar_id in (select id from public.avatars where consent_id = new.id)
      or v.persona_id in (select id from public.personas p
                          where p.avatar_id in (select id from public.avatars where consent_id = new.id)
                             or p.voice_id in (select id from public.voices where consent_id = new.id)));
  get diagnostics n_videos = row_count;
  perform public.audit(new.org_id, coalesce(auth.uid()::text, 'service'), 'revoke_cascade',
    'consent_record', new.id::text,
    jsonb_build_object('avatars', n_avatars, 'voices', n_voices, 'personas', n_personas,
                       'sessions', n_sessions, 'videos', n_videos));
  perform public.queue_webhook(new.org_id, 'consent.revoked',
    jsonb_build_object('consent_id', new.id, 'avatars_disabled', n_avatars, 'voices_disabled', n_voices));
  return new;
end;
$$;
create trigger consent_records_revoke after update of status on public.consent_records
  for each row execute function public.revoke_cascade();

-- ---------------------------------------------------------------- sign clips (M6 guard)

-- Platform-managed list of sign language reviewers; `deaf` is what the release rule counts.
create table public.sign_reviewers (
  user_id    uuid primary key references auth.users (id) on delete cascade,
  deaf       boolean not null,
  languages  text[] not null default '{}',
  created_at timestamptz not null default now()
);

create table public.sign_clips (
  id            uuid primary key default gen_random_uuid(),
  org_id        uuid not null references public.organisations (id) on delete cascade,
  text          text not null,
  language      text not null check (language in ('ugsl', 'asl')),
  motion_ref    text,
  render_ref    text,
  review_status text not null default 'draft'
                check (review_status in ('draft', 'in_review', 'approved', 'released', 'rejected')),
  created_at    timestamptz not null default now()
);
create index sign_clips_org on public.sign_clips (org_id);

create table public.sign_reviews (
  clip_id     uuid not null references public.sign_clips (id) on delete cascade,
  reviewer_id uuid not null references public.sign_reviewers (user_id) on delete restrict,
  score       int not null check (score between 1 and 5),
  approved    boolean not null,
  notes       text,
  created_at  timestamptz not null default now(),
  primary key (clip_id, reviewer_id)
);

create function public.sign_release_guard()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  approvals int;
begin
  if new.review_status = 'released' and old.review_status is distinct from 'released' then
    select count(*) into approvals
    from public.sign_reviews r join public.sign_reviewers s on s.user_id = r.reviewer_id
    where r.clip_id = new.id and r.approved and r.score >= 4 and s.deaf;
    if approvals < 2 then
      raise exception 'sign clip % needs two approvals scoring 4 or more from Deaf reviewers (has %)',
        new.id, approvals using errcode = 'check_violation';
    end if;
  end if;
  return new;
end;
$$;
create trigger sign_clips_release before update of review_status on public.sign_clips
  for each row execute function public.sign_release_guard();

-- ---------------------------------------------------------------- row-level security

alter table public.organisations      enable row level security;
alter table public.members            enable row level security;
alter table public.api_keys           enable row level security;
alter table public.avatar_subjects    enable row level security;
alter table public.consent_records    enable row level security;
alter table public.avatars            enable row level security;
alter table public.voices             enable row level security;
alter table public.training_media     enable row level security;
alter table public.personas           enable row level security;
alter table public.knowledge_documents enable row level security;
alter table public.tools              enable row level security;
alter table public.sessions           enable row level security;
alter table public.transcripts        enable row level security;
alter table public.video_jobs         enable row level security;
alter table public.usage_events       enable row level security;
alter table public.webhook_endpoints  enable row level security;
alter table public.webhook_deliveries enable row level security;
alter table public.audit_events       enable row level security;
alter table public.sign_reviewers     enable row level security;
alter table public.sign_clips         enable row level security;
alter table public.sign_reviews       enable row level security;

-- Organisations: members read; owners and admins edit. Creating one goes through the API
-- (service role), which also adds the creator as owner.
create policy organisations_read on public.organisations for select to authenticated
  using (public.is_member(id));
create policy organisations_edit on public.organisations for update to authenticated
  using (public.is_member(id, public.admin_roles())) with check (public.is_member(id, public.admin_roles()));

create policy members_read on public.members for select to authenticated
  using (public.is_member(org_id));
create policy members_manage on public.members for all to authenticated
  using (public.is_member(org_id, public.admin_roles())) with check (public.is_member(org_id, public.admin_roles()));

-- Keys: owners and admins see the list (hashes are useless without the key); issuing goes
-- through the API so the plain key is shown once and never stored.
create policy api_keys_read on public.api_keys for select to authenticated
  using (public.is_member(org_id, public.admin_roles()));
create policy api_keys_revoke on public.api_keys for update to authenticated
  using (public.is_member(org_id, public.admin_roles())) with check (public.is_member(org_id, public.admin_roles()));

create policy avatar_subjects_read on public.avatar_subjects for select to authenticated
  using (exists (select 1 from public.consent_records c
                 where c.subject_id = avatar_subjects.id and public.is_member(c.org_id, public.admin_roles())));

-- Consent records are created and verified by the consent service (service role); owners and
-- admins can read and revoke.
create policy consent_records_read on public.consent_records for select to authenticated
  using (public.is_member(org_id, public.admin_roles()));
create policy consent_records_revoke on public.consent_records for update to authenticated
  using (public.is_member(org_id, public.admin_roles()))
  with check (public.is_member(org_id, public.admin_roles()) and status = 'revoked');

-- Stock avatars and voices (platform organisation) are readable by every signed-in user.
create policy avatars_read on public.avatars for select to authenticated
  using (public.is_member(org_id) or public.is_platform_org(org_id));
create policy avatars_write on public.avatars for all to authenticated
  using (public.is_member(org_id, public.writer_roles())) with check (public.is_member(org_id, public.writer_roles()));
create policy voices_read on public.voices for select to authenticated
  using (public.is_member(org_id) or public.is_platform_org(org_id));
create policy voices_write on public.voices for all to authenticated
  using (public.is_member(org_id, public.writer_roles())) with check (public.is_member(org_id, public.writer_roles()));

create policy training_media_read on public.training_media for select to authenticated
  using (public.is_member(org_id, public.writer_roles()));

create policy personas_read on public.personas for select to authenticated using (public.is_member(org_id));
create policy personas_write on public.personas for all to authenticated
  using (public.is_member(org_id, public.writer_roles())) with check (public.is_member(org_id, public.writer_roles()));
create policy knowledge_documents_read on public.knowledge_documents for select to authenticated
  using (public.is_member(org_id));
create policy knowledge_documents_write on public.knowledge_documents for all to authenticated
  using (public.is_member(org_id, public.writer_roles())) with check (public.is_member(org_id, public.writer_roles()));
create policy tools_read on public.tools for select to authenticated using (public.is_member(org_id));
create policy tools_write on public.tools for all to authenticated
  using (public.is_member(org_id, public.writer_roles())) with check (public.is_member(org_id, public.writer_roles()));

-- Sessions, transcripts, videos and usage are written by servers; members read.
create policy sessions_read on public.sessions for select to authenticated using (public.is_member(org_id));
create policy transcripts_read on public.transcripts for select to authenticated using (public.is_member(org_id));
create policy video_jobs_read on public.video_jobs for select to authenticated using (public.is_member(org_id));
create policy usage_events_read on public.usage_events for select to authenticated using (public.is_member(org_id));

create policy webhook_endpoints_read on public.webhook_endpoints for select to authenticated
  using (public.is_member(org_id, public.admin_roles()));
create policy webhook_endpoints_manage on public.webhook_endpoints for all to authenticated
  using (public.is_member(org_id, public.admin_roles())) with check (public.is_member(org_id, public.admin_roles()));
create policy webhook_deliveries_read on public.webhook_deliveries for select to authenticated
  using (public.is_member(org_id, public.admin_roles()));

create policy audit_events_read on public.audit_events for select to authenticated
  using (public.is_member(org_id, public.admin_roles()));

create policy sign_clips_read on public.sign_clips for select to authenticated using (public.is_member(org_id));
create policy sign_reviews_own on public.sign_reviews for all to authenticated
  using (reviewer_id = auth.uid()) with check (reviewer_id = auth.uid());

-- ---------------------------------------------------------------- privileges

-- Nothing for anonymous callers: the consent page and revocation link go through server routes.
revoke all on all tables in schema public from anon;
revoke execute on all functions in schema public from anon, public;
grant execute on function public.is_member(uuid, text[]), public.is_platform_org(uuid),
  public.writer_roles(), public.admin_roles() to authenticated, service_role;
grant execute on all functions in schema public to service_role;
-- Signing secrets: the service role signs deliveries; dashboard users never read them back.
-- A column revoke does nothing while the table-level grant (Supabase's default) stands, so the
-- table grant goes and every other column is granted by name.
revoke select, insert, update on public.webhook_endpoints from authenticated;
grant select (id, org_id, url, events, enabled, created_at) on public.webhook_endpoints to authenticated;
grant insert (org_id, url, events, enabled), update (url, events, enabled)
  on public.webhook_endpoints to authenticated;
-- The audit log is written only through the triggers and public.audit().
revoke insert, update, delete, truncate on public.audit_events from authenticated;
