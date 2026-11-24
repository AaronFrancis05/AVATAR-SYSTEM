-- Stock library: the platform organisation and the stock avatars and voices it owns (FR-AVT-01).
-- Safe to run again. Not a migration, so the schema tests in packages/db keep their own fixtures;
-- applied to the live project with `npx supabase db query --linked -f supabase/seed.sql`.
--
-- AV-01 "Amara" is a synthetic MPFB2 character (CC0, LICENSES.yaml AV-01), not a real person, so
-- the platform's consent record for her stands for the asset licence, not a person's consent.
-- Anything modelled on a real person needs that person's own verified consent record instead.

insert into public.organisations (id, name, is_platform)
values ('a0000000-0000-4000-8000-000000000001', 'Avatar Platform', true)
on conflict (id) do nothing;

insert into public.avatar_subjects (id, name)
values ('a0000000-0000-4000-8000-000000000101',
        'AV-01 Amara: synthetic MPFB2 character (CC0), not a real person')
on conflict (id) do nothing;

insert into public.consent_records (id, org_id, subject_id, purpose, scope, status, verified_at)
values ('a0000000-0000-4000-8000-000000000201', 'a0000000-0000-4000-8000-000000000001',
        'a0000000-0000-4000-8000-000000000101',
        'Stock library: synthetic character under CC0 (LICENSES.yaml AV-01); no real person',
        '{avatar,voice,video,live}', 'verified', now())
on conflict (id) do nothing;

insert into public.avatars (id, org_id, name, type, subject_id, consent_id, assets, status)
values ('a0000000-0000-4000-8000-000000000301', 'a0000000-0000-4000-8000-000000000001', 'Amara',
        'stock', 'a0000000-0000-4000-8000-000000000101', 'a0000000-0000-4000-8000-000000000201',
        '{"spec": "AV-01"}', 'ready')
on conflict (id) do nothing;

-- AV-02 "Daniel": synthetic MPFB2 character (CC0, LICENSES.yaml AV-02), not a real person.
-- 'processing' until his web export and rig check pass; the API lists and serves stock avatars
-- only when 'ready', so he stays out of personas until then. Flip with:
--   update public.avatars set status = 'ready' where id = 'a0000000-0000-4000-8000-000000000302';
insert into public.avatar_subjects (id, name)
values ('a0000000-0000-4000-8000-000000000102',
        'AV-02 Daniel: synthetic MPFB2 character (CC0), not a real person')
on conflict (id) do nothing;

insert into public.consent_records (id, org_id, subject_id, purpose, scope, status, verified_at)
values ('a0000000-0000-4000-8000-000000000202', 'a0000000-0000-4000-8000-000000000001',
        'a0000000-0000-4000-8000-000000000102',
        'Stock library: synthetic character under CC0 (LICENSES.yaml AV-02); no real person',
        '{avatar,voice,video,live}', 'verified', now())
on conflict (id) do nothing;

insert into public.avatars (id, org_id, name, type, subject_id, consent_id, assets, status)
values ('a0000000-0000-4000-8000-000000000302', 'a0000000-0000-4000-8000-000000000001', 'Daniel',
        'stock', 'a0000000-0000-4000-8000-000000000102', 'a0000000-0000-4000-8000-000000000202',
        '{"spec": "AV-02"}', 'processing')
on conflict (id) do nothing;

-- The voice the agent speaks with today (services/agent: TTS_PROVIDER default). A provider's
-- stock voice is not a person's likeness, so it carries no subject.
insert into public.voices (id, org_id, name, language, type, provider, provider_voice, consent_id, status)
values ('a0000000-0000-4000-8000-000000000401', 'a0000000-0000-4000-8000-000000000001',
        'Sonic-3 English', 'en', 'stock', 'livekit-inference', 'cartesia/sonic-3',
        'a0000000-0000-4000-8000-000000000201', 'ready')
on conflict (id) do nothing;

-- Luganda and Swahili voices: Sunbird's Orpheus-3B speakers, one female and one male per language
-- (FR-VOC-01), from GET /tasks/voice/speakers on 2026-11-22. provider_voice is the speaker's
-- name, which Sunbird scopes by language, so the agent reads both (services/agent sunbird.py).
insert into public.voices (id, org_id, name, language, type, provider, provider_voice, consent_id, status)
values
  ('a0000000-0000-4000-8000-000000000402', 'a0000000-0000-4000-8000-000000000001',
   'Namuli (Luganda, female)', 'lg', 'stock', 'sunbird', 'Namuli', 'a0000000-0000-4000-8000-000000000201', 'ready'),
  ('a0000000-0000-4000-8000-000000000403', 'a0000000-0000-4000-8000-000000000001',
   'Kato (Luganda, male)', 'lg', 'stock', 'sunbird', 'Kato', 'a0000000-0000-4000-8000-000000000201', 'ready'),
  ('a0000000-0000-4000-8000-000000000404', 'a0000000-0000-4000-8000-000000000001',
   'Rehema (Swahili, female)', 'sw', 'stock', 'sunbird', 'Rehema', 'a0000000-0000-4000-8000-000000000201', 'ready'),
  ('a0000000-0000-4000-8000-000000000405', 'a0000000-0000-4000-8000-000000000001',
   'Salim (Swahili, male)', 'sw', 'stock', 'sunbird', 'Salim', 'a0000000-0000-4000-8000-000000000201', 'ready')
on conflict (id) do nothing;
