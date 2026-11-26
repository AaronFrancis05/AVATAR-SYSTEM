-- Revocation that finishes (FR-CNS-04: "revocation disables within 10 minutes"; FR-AVT-07: "delete
-- derived assets on revocation").
--
-- revoke_cascade (core schema) already disables the avatars, voices and personas made from a
-- revoked consent, marks their live sessions `ending` and cancels queued videos, all in the same
-- transaction. What it cannot do from the database is close the LiveKit rooms or delete stored
-- files, and it left completed videos alone. Those are finished by the web app
-- (apps/web/src/server/revocation.ts) in two steps:
--
--   revocation_complete(consent)  ends the sessions, withdraws every video made from the likeness
--                                 and returns the rooms to close and the files to delete;
--   revocation_confirm(consent)   after the app has done that: clears the file references and
--                                 training media, stamps revocation_done_at, keeps a deletion
--                                 certificate on the record and audits it.
--
-- The app runs both straight after a person revokes on /revoke, and again from the every-minute
-- webhook sweep for any revoked consent without revocation_done_at, so a failure is retried within
-- a minute and revocation completes well inside 10 minutes. Both steps are safe to repeat.

alter table public.consent_records
  add column revocation_done_at timestamptz,
  add column certificate jsonb;

-- The person behind a revocation code: revokes every consent they gave that is still in force and
-- returns all their revoked consent IDs (so asking twice shows the certificate again). Null for an
-- unknown code. The code itself never reaches the database, only its SHA-256.
create function public.revoke_subject(token_hash_in text)
returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  subject uuid;
begin
  if token_hash_in !~ '^[0-9a-f]{64}$' then
    return null;
  end if;
  select id into subject from public.avatar_subjects where revocation_token_hash = token_hash_in;
  if subject is null then
    return null;
  end if;
  update public.consent_records set status = 'revoked', revoked_at = now()
  where subject_id = subject and status in ('pending', 'verified');
  return jsonb_build_object('subject_id', subject, 'consents',
    coalesce((select jsonb_agg(id order by created_at) from public.consent_records
              where subject_id = subject and status = 'revoked'), '[]'::jsonb));
end;
$$;

create function public.revocation_complete(consent_in uuid)
returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  c public.consent_records;
  v_personas uuid[]; v_avatars uuid[];
  v_rooms text[]; v_files text[]; v_voices jsonb;
begin
  select * into c from public.consent_records where id = consent_in;
  if c.id is null or c.status <> 'revoked' then
    raise exception 'consent % is not revoked', consent_in using errcode = 'check_violation';
  end if;
  select coalesce(array_agg(id), '{}') into v_avatars from public.avatars where consent_id = c.id;
  select coalesce(array_agg(p.id), '{}') into v_personas from public.personas p
  where p.avatar_id = any (v_avatars) or p.voice_id in (select id from public.voices where consent_id = c.id);

  update public.sessions s set state = 'ended', ended_at = now(), end_reason = 'consent_revoked',
    active_seconds = case when s.started_at is null then 0
                          else round(extract(epoch from now() - s.started_at)::numeric, 3) end
  where s.persona_id = any (v_personas)
    and s.state in ('requested', 'provisioning', 'waiting_for_client', 'active', 'recovering', 'ending');
  -- Every room ended for this revocation, including ones a first attempt already ended: closing a
  -- closed room is harmless, and a crash between the steps must not leave a call running.
  select coalesce(array_agg(distinct s.room) filter (where s.room is not null), '{}') into v_rooms
  from public.sessions s
  where s.persona_id = any (v_personas) and s.end_reason = 'consent_revoked' and s.ended_at >= c.revoked_at;

  update public.video_jobs v set status = 'cancelled', delete_after = now()
  where (v.avatar_id = any (v_avatars) or v.persona_id = any (v_personas)) and v.status in ('queued', 'rendering', 'completed');
  select coalesce(array_agg(f), '{}') into v_files from (
    select v.output_ref as f from public.video_jobs v
    where (v.avatar_id = any (v_avatars) or v.persona_id = any (v_personas)) and v.output_ref is not null
    union all
    select jsonb_array_elements_text(t.files) from public.training_media t where t.avatar_id = any (v_avatars)
    union all
    select jsonb_array_elements_text(a.assets -> 'files') from public.avatars a
    where a.id = any (v_avatars) and jsonb_typeof(a.assets -> 'files') = 'array'
  ) x;
  -- Cloned voices live at the speech provider; until their deletion API is wired, they are listed
  -- on the certificate and in the audit log for the operator to delete there.
  select coalesce(jsonb_agg(jsonb_build_object('provider', provider, 'voice', provider_voice)), '[]') into v_voices
  from public.voices where consent_id = c.id and type = 'cloned';
  return jsonb_build_object('rooms', to_jsonb(v_rooms), 'files', to_jsonb(v_files), 'provider_voices', v_voices);
end;
$$;

create function public.revocation_confirm(consent_in uuid, rooms_closed int, files_deleted int)
returns jsonb
language plpgsql security definer set search_path = ''
as $$
declare
  c public.consent_records;
  v_avatars uuid[]; v_personas uuid[]; cert jsonb;
begin
  select * into c from public.consent_records where id = consent_in for update;
  if c.id is null or c.status <> 'revoked' then
    raise exception 'consent % is not revoked', consent_in using errcode = 'check_violation';
  end if;
  if c.revocation_done_at is not null then
    return c.certificate;  -- already finished: the same certificate
  end if;
  select coalesce(array_agg(id), '{}') into v_avatars from public.avatars where consent_id = c.id;
  select coalesce(array_agg(p.id), '{}') into v_personas from public.personas p
  where p.avatar_id = any (v_avatars) or p.voice_id in (select id from public.voices where consent_id = c.id);

  update public.video_jobs set output_ref = null
  where (avatar_id = any (v_avatars) or persona_id = any (v_personas)) and output_ref is not null;
  delete from public.training_media where avatar_id = any (v_avatars);
  update public.avatars set assets = assets - 'files' where id = any (v_avatars) and assets ? 'files';

  cert := jsonb_build_object(
    'consent_id', c.id, 'purpose', c.purpose, 'revoked_at', c.revoked_at, 'completed_at', now(),
    'minutes_taken', round(extract(epoch from now() - c.revoked_at)::numeric / 60, 1),
    'avatars_disabled', (select count(*) from public.avatars where id = any (v_avatars) and status = 'disabled'),
    'voices_disabled', (select count(*) from public.voices where consent_id = c.id and status = 'disabled'),
    'personas_disabled', (select count(*) from public.personas where id = any (v_personas) and status = 'disabled'),
    'live_calls_ended', rooms_closed, 'files_deleted', files_deleted,
    'videos_withdrawn', (select count(*) from public.video_jobs
                         where (avatar_id = any (v_avatars) or persona_id = any (v_personas)) and status = 'cancelled'),
    'provider_voices_to_delete', (select coalesce(jsonb_agg(jsonb_build_object('provider', provider, 'voice', provider_voice)), '[]')
                                  from public.voices where consent_id = c.id and type = 'cloned'));
  update public.consent_records set revocation_done_at = now(), certificate = cert where id = c.id;
  perform public.audit(c.org_id, 'system:revocation', 'revocation.completed', 'consent_record', c.id::text, cert);
  -- A cloned voice at the provider is still a manual deletion: tell the operator now
  -- (abuse_mail, 20261126170000; a no-op without its Vault secrets).
  if jsonb_array_length(cert -> 'provider_voices_to_delete') > 0 then
    perform public.abuse_mail('Revocation: delete a cloned voice at the provider',
      'Consent ' || c.id::text || ' was revoked and its likeness is disabled. Delete these voices at the provider '
      || 'within 2 working days, then note it in the audit log:' || chr(10) || (cert -> 'provider_voices_to_delete')::text);
  end if;
  return cert;
end;
$$;

revoke execute on function public.revoke_subject(text), public.revocation_complete(uuid),
  public.revocation_confirm(uuid, int, int) from public, anon, authenticated;
grant execute on function public.revoke_subject(text), public.revocation_complete(uuid),
  public.revocation_confirm(uuid, int, int) to service_role;
