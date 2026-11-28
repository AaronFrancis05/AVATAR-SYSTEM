-- Metering and monthly allowances (FR-BIL-01 metering; FR-BIL-02 prepaid credits, here as a free
-- monthly allowance in test mode: warn at 20% left, stop at zero; no card payments).
--
-- Usage is recorded by the database itself, so every path counts the same: a session that ends
-- (agent, API, dashboard, takedown or revocation) adds its active seconds, and a video that
-- completes adds its length (video_jobs.duration_s, set by the renderer). The agent adds LLM tokens.
--
-- New sessions and videos are refused once the organisation's allowance for the calendar month
-- (East Africa Time) is used up: SQLSTATE PT402, which PostgREST returns as HTTP 402. The agent
-- reads what is left when a call starts and ends the call when it runs out. The platform's own
-- organisation has no limit, and only the free plan has one until paid plans exist.

create table public.plan_allowances (
  plan          text primary key check (plan in ('free', 'starter', 'pro', 'enterprise')),
  live_seconds  int check (live_seconds is null or live_seconds >= 0),   -- per month; null: no limit
  video_seconds int check (video_seconds is null or video_seconds >= 0)
);
insert into public.plan_allowances (plan, live_seconds, video_seconds) values
  ('free', 3600, 600),   -- 60 live minutes, 10 video minutes (Aaron, 2026-11-26)
  ('starter', null, null), ('pro', null, null), ('enterprise', null, null);
alter table public.plan_allowances enable row level security;
create policy plan_allowances_read on public.plan_allowances for select to authenticated using (true);
revoke insert, update, delete, truncate on public.plan_allowances from anon, authenticated;

alter table public.video_jobs add column duration_s numeric(10, 3) check (duration_s is null or duration_s >= 0);
comment on column public.video_jobs.duration_s is 'Length of the rendered video in seconds, set by the renderer';

-- The start of this calendar month in East Africa Time, where the pilot's customers are.
create function public.usage_month_start()
returns timestamptz
language sql stable set search_path = ''
as $$ select (date_trunc('month', now() at time zone 'Africa/Kampala')) at time zone 'Africa/Kampala' $$;

-- This month's usage against the allowance. Members may ask for their own organisation; the
-- service role for any. *_left is null when there is no limit.
create function public.org_allowance(org uuid)
returns jsonb
language plpgsql stable security definer set search_path = ''
as $$
declare
  o public.organisations; a public.plan_allowances;
  since timestamptz := public.usage_month_start();
  live_used numeric; video_used numeric; live_allowed int; video_allowed int;
  caller uuid;
begin
  -- Null for the service role and for the database's own triggers.
  begin
    caller := auth.uid();
  exception when others then
    caller := null;
  end;
  if caller is not null and not public.is_member(org) then
    raise exception 'not a member of this organisation' using errcode = 'insufficient_privilege';
  end if;
  select * into o from public.organisations where id = org;
  if o.id is null then
    return null;
  end if;
  select * into a from public.plan_allowances where plan = o.plan;
  live_allowed := case when o.is_platform then null else a.live_seconds end;
  video_allowed := case when o.is_platform then null else a.video_seconds end;
  select coalesce(sum(quantity) filter (where kind in ('live_seconds_3d', 'live_seconds_2d')), 0),
         coalesce(sum(quantity) filter (where kind = 'video_seconds'), 0)
    into live_used, video_used
  from public.usage_events where org_id = org and at >= since;
  return jsonb_build_object(
    'plan', o.plan, 'month_start', since,
    'live_used_s', round(live_used, 1), 'live_allowed_s', live_allowed,
    'live_left_s', case when live_allowed is null then null else greatest(live_allowed - live_used, 0) end,
    'video_used_s', round(video_used, 1), 'video_allowed_s', video_allowed,
    'video_left_s', case when video_allowed is null then null else greatest(video_allowed - video_used, 0) end,
    'warn', (live_allowed is not null and live_allowed - live_used < 0.2 * live_allowed)
         or (video_allowed is not null and video_allowed - video_used < 0.2 * video_allowed));
end;
$$;

-- ---------------------------------------------------------------- recording usage

create function public.meter_session()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.state in ('ended', 'failed') and old.state not in ('ended', 'failed') and coalesce(new.active_seconds, 0) > 0 then
    insert into public.usage_events (org_id, session_id, kind, quantity)
    values (new.org_id, new.id, case when new.mode = '3d' then 'live_seconds_3d' else 'live_seconds_2d' end, new.active_seconds);
  end if;
  return new;
end;
$$;
create trigger sessions_meter after update of state on public.sessions
  for each row execute function public.meter_session();

create function public.meter_video()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.status = 'completed' and old.status <> 'completed' and coalesce(new.duration_s, 0) > 0 then
    insert into public.usage_events (org_id, video_job_id, kind, quantity)
    values (new.org_id, new.id, 'video_seconds', new.duration_s);
  end if;
  return new;
end;
$$;
create trigger video_jobs_meter after update of status on public.video_jobs
  for each row execute function public.meter_video();

-- ---------------------------------------------------------------- stopping at zero

create function public.check_live_allowance()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  a jsonb := public.org_allowance(new.org_id);
begin
  if (a ->> 'live_left_s') is not null and (a ->> 'live_left_s')::numeric <= 0 then
    raise exception 'This organisation has used its % free live minutes for this month',
      round((a ->> 'live_allowed_s')::numeric / 60) using errcode = 'PT402';
  end if;
  return new;
end;
$$;
create trigger sessions_allowance before insert on public.sessions
  for each row execute function public.check_live_allowance();

-- A video is checked against its expected length: about 15 characters of script a second.
create function public.check_video_allowance()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  a jsonb := public.org_allowance(new.org_id);
  expected numeric := greatest(5, length(new.script) / 15.0);
begin
  if (a ->> 'video_left_s') is not null and expected > (a ->> 'video_left_s')::numeric then
    raise exception 'This video needs about % s but % s of this month''s % free video minutes are left',
      round(expected), round((a ->> 'video_left_s')::numeric), round((a ->> 'video_allowed_s')::numeric / 60)
      using errcode = 'PT402';
  end if;
  return new;
end;
$$;
create trigger video_jobs_allowance before insert on public.video_jobs
  for each row execute function public.check_video_allowance();

revoke execute on function public.usage_month_start() from public, anon, authenticated;
revoke execute on function public.org_allowance(uuid) from public, anon;
grant execute on function public.org_allowance(uuid) to authenticated, service_role;
revoke execute on function public.meter_session(), public.meter_video(), public.check_live_allowance(),
  public.check_video_allowance() from public, anon, authenticated;
