-- Abuse reports and takedown (FR-SAF-05: "an abuse report form and takedown within 48 hours").
--
-- Anyone can report a persona, video or session from the public /report page, without an account.
-- The web app inserts with the service role; nobody else can read or write this table. Platform
-- admins work the queue in the dashboard (/dashboard/reports), where takedown and dismiss call the
-- functions below, which also write the audit log (FR-SAF-04).
--
-- Each new report emails the platform's alert address at once, and an hourly sweep emails again
-- for any report still open six hours before its deadline. Mail goes through Resend over pg_net,
-- with the key and the address in Vault (`resend_api_key`, `abuse_alert_to`); without them the
-- functions do nothing, so a local database or a branch never sends mail.

create table public.abuse_reports (
  id             uuid primary key default gen_random_uuid(),
  target_type    text not null check (target_type in ('persona', 'video', 'session', 'other')),
  target_ref     text not null check (length(target_ref) between 1 and 500),
  category       text not null check (category in ('sexual', 'minors', 'hate', 'fraud', 'impersonation',
                                                   'election_misinformation', 'likeness_without_consent', 'other')),
  description    text not null check (length(description) between 10 and 4000),
  reporter_email text check (reporter_email is null or length(reporter_email) <= 320),
  -- Filled from target_ref when it holds the ID of something on the platform (abuse_resolve).
  org_id         uuid references public.organisations (id) on delete set null,
  persona_id     uuid references public.personas (id) on delete set null,
  video_job_id   uuid references public.video_jobs (id) on delete set null,
  session_id     uuid references public.sessions (id) on delete set null,
  status         text not null default 'new' check (status in ('new', 'reviewing', 'actioned', 'dismissed')),
  due_at         timestamptz not null default now() + interval '48 hours',
  reminded_at    timestamptz,
  handled_by     uuid references auth.users (id) on delete set null,
  handled_at     timestamptz,
  resolution     text check (resolution is null or length(resolution) <= 2000),
  created_at     timestamptz not null default now()
);
create index abuse_reports_open on public.abuse_reports (due_at) where status in ('new', 'reviewing');
alter table public.abuse_reports enable row level security;
revoke all on public.abuse_reports from anon, authenticated;

-- ---------------------------------------------------------------- linking a report to its target

-- The first UUID in what the reporter pasted (an ID or a link) is looked up as a persona, a video
-- job and a session, in that order of the reported type. A session or video also names its persona,
-- so a takedown can reach the source.
create function public.abuse_resolve()
returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  ref uuid;
begin
  begin
    ref := substring(new.target_ref from '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')::uuid;
  exception when others then
    ref := null;
  end;
  if ref is null then
    return new;
  end if;
  select p.id, p.org_id into new.persona_id, new.org_id from public.personas p where p.id = ref;
  if new.persona_id is null then
    select v.id, v.persona_id, v.org_id into new.video_job_id, new.persona_id, new.org_id
    from public.video_jobs v where v.id = ref;
  end if;
  if new.persona_id is null and new.video_job_id is null then
    select s.id, s.persona_id, s.org_id into new.session_id, new.persona_id, new.org_id
    from public.sessions s where s.id = ref;
  end if;
  return new;
end;
$$;
create trigger abuse_reports_resolve before insert on public.abuse_reports
  for each row execute function public.abuse_resolve();

-- ---------------------------------------------------------------- alert mail

-- Sends one plain-text email to the alert address through Resend. A no-op without pg_net or the
-- Vault secrets. Never raises: a report must be saved even if mail is down.
create function public.abuse_mail(subject text, body text)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
  key text; recipient text;
begin
  if not exists (select 1 from pg_extension where extname = 'pg_net')
     or not exists (select 1 from pg_namespace where nspname = 'vault') then
    return;
  end if;
  execute $q$select decrypted_secret from vault.decrypted_secrets where name = 'resend_api_key'$q$ into key;
  execute $q$select decrypted_secret from vault.decrypted_secrets where name = 'abuse_alert_to'$q$ into recipient;
  if key is null or recipient is null then
    return;
  end if;
  execute $q$select net.http_post(url := 'https://api.resend.com/emails', body := $1,
                                  headers := $2, timeout_milliseconds := 10000)$q$
    using jsonb_build_object('from', 'Remwa Avatars safety <alerts@avatars.remwa.tech>', 'to', jsonb_build_array(recipient),
                             'subject', subject, 'text', body),
          jsonb_build_object('Authorization', 'Bearer ' || key, 'Content-Type', 'application/json');
exception when others then
  raise warning 'abuse alert mail failed: %', sqlerrm;
end;
$$;

create function public.abuse_reported()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  perform public.audit(new.org_id, 'public', 'abuse.reported', 'abuse_report', new.id::text,
    jsonb_build_object('category', new.category, 'target_type', new.target_type,
                       'persona_id', new.persona_id, 'video_job_id', new.video_job_id, 'session_id', new.session_id));
  perform public.abuse_mail(
    'Abuse report: ' || replace(new.category, '_', ' ') || ' (' || new.target_type || ')',
    'A new abuse report needs action by ' || to_char(new.due_at at time zone 'Africa/Kampala', 'Dy DD Mon HH24:MI') || ' EAT (48 hours).' || chr(10) || chr(10) ||
    'Category: ' || new.category || chr(10) ||
    'Target: ' || new.target_type || ' ' || left(new.target_ref, 200) || chr(10) ||
    'Matched: ' || coalesce('persona ' || new.persona_id::text, 'nothing on the platform') || chr(10) ||
    'Reporter email given: ' || case when new.reporter_email is null then 'no' else 'yes' end || chr(10) || chr(10) ||
    left(new.description, 1500) || chr(10) || chr(10) ||
    'Review: https://avatars.remwa.tech/dashboard/reports');
  return new;
end;
$$;
create trigger abuse_reports_alert after insert on public.abuse_reports
  for each row execute function public.abuse_reported();

-- Hourly: one reminder for each open report within six hours of its deadline (or past it).
create function public.abuse_deadline_sweep()
returns int
language plpgsql security definer set search_path = ''
as $$
declare
  r record; n int := 0;
begin
  for r in
    update public.abuse_reports set reminded_at = now()
    where status in ('new', 'reviewing') and reminded_at is null and due_at < now() + interval '6 hours'
    returning id, category, due_at
  loop
    perform public.abuse_mail('Abuse report due soon: ' || replace(r.category, '_', ' '),
      'Report ' || r.id::text || ' must be actioned by ' ||
      to_char(r.due_at at time zone 'Africa/Kampala', 'Dy DD Mon HH24:MI') || ' EAT.' || chr(10) ||
      'Review: https://avatars.remwa.tech/dashboard/reports');
    n := n + 1;
  end loop;
  return n;
end;
$$;

-- ---------------------------------------------------------------- takedown and dismiss

-- Takes the reported content down: disables the persona (which stops new sessions and renders),
-- ends its live sessions, and withdraws the video (queued or rendering ones are cancelled, a
-- completed one loses its links). Returns the LiveKit rooms to close and the stored files to
-- delete, which the web app does next. Safe to call twice.
create function public.abuse_takedown(report_in uuid, actor_in uuid, note_in text)
returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  r public.abuse_reports;
  rooms text[] := '{}'; files text[] := '{}';
  n_sessions int := 0; n_videos int := 0; persona_off boolean := false;
begin
  select * into r from public.abuse_reports where id = report_in for update;
  if r.id is null then
    raise exception 'no such report' using errcode = 'no_data_found';
  end if;
  if r.persona_id is null and r.video_job_id is null then
    raise exception 'nothing on the platform matches this report; dismiss it or act by hand'
      using errcode = 'check_violation';
  end if;
  if r.persona_id is not null then
    update public.personas set status = 'disabled', updated_at = now()
    where id = r.persona_id and status <> 'disabled';
    persona_off := found;
    with ended as (
      update public.sessions s set state = 'ended', ended_at = now(), end_reason = 'abuse_takedown',
        active_seconds = case when s.started_at is null then 0
                              else round(extract(epoch from now() - s.started_at)::numeric, 3) end
      where s.persona_id = r.persona_id
        and s.state in ('requested', 'provisioning', 'waiting_for_client', 'active', 'recovering', 'ending')
      returning s.room
    )
    select coalesce(array_agg(room) filter (where room is not null), '{}'), count(*) into rooms, n_sessions from ended;
  end if;
  with withdrawn as (
    update public.video_jobs v set status = 'cancelled', delete_after = now()
    where v.status in ('queued', 'rendering', 'completed')
      and (v.id = r.video_job_id or (r.persona_id is not null and v.persona_id = r.persona_id))
    returning v.output_ref
  )
  select coalesce(array_agg(output_ref) filter (where output_ref is not null), '{}'), count(*) into files, n_videos from withdrawn;
  update public.abuse_reports set status = 'actioned', handled_by = actor_in, handled_at = now(),
    resolution = left(coalesce(note_in, ''), 2000)
  where id = report_in;
  perform public.audit(r.org_id, 'user:' || actor_in::text, 'abuse.takedown', 'abuse_report', r.id::text,
    jsonb_build_object('persona_id', r.persona_id, 'persona_disabled', persona_off, 'sessions_ended', n_sessions,
                       'videos_withdrawn', n_videos, 'hours_to_action', round(extract(epoch from now() - r.created_at) / 3600, 1)));
  return jsonb_build_object('rooms', to_jsonb(rooms), 'files', to_jsonb(files), 'persona_disabled', persona_off,
                            'sessions_ended', n_sessions, 'videos_withdrawn', n_videos);
end;
$$;

create function public.abuse_dismiss(report_in uuid, actor_in uuid, note_in text)
returns void
language plpgsql security definer set search_path = ''
as $$
declare
  r public.abuse_reports;
begin
  if length(coalesce(trim(note_in), '')) < 3 then
    raise exception 'say why the report is dismissed' using errcode = 'check_violation';
  end if;
  update public.abuse_reports set status = 'dismissed', handled_by = actor_in, handled_at = now(),
    resolution = left(note_in, 2000)
  where id = report_in and status in ('new', 'reviewing')
  returning * into r;
  if r.id is null then
    raise exception 'no open report with that id' using errcode = 'no_data_found';
  end if;
  perform public.audit(r.org_id, 'user:' || actor_in::text, 'abuse.dismissed', 'abuse_report', r.id::text,
    jsonb_build_object('category', r.category));
end;
$$;

revoke execute on function public.abuse_resolve(), public.abuse_reported(), public.abuse_mail(text, text),
  public.abuse_deadline_sweep(), public.abuse_takedown(uuid, uuid, text), public.abuse_dismiss(uuid, uuid, text)
  from public, anon, authenticated;
grant execute on function public.abuse_deadline_sweep(), public.abuse_takedown(uuid, uuid, text),
  public.abuse_dismiss(uuid, uuid, text) to service_role;

do $$
begin
  if exists (select 1 from pg_extension where extname = 'pg_cron') then
    perform cron.schedule('abuse-deadline-sweep', '7 * * * *', 'select public.abuse_deadline_sweep()');
  end if;
end;
$$;
