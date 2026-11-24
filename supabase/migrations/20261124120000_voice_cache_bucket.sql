-- Greeting audio shared by every agent container (services/agent sunbird.py). Sunbird voices a
-- greeting in 6 to 9 s, and a just-started agent once waited over 90 s for it (2026-11-24); stored
-- here, any container plays it at once.
--
-- Private: only the service key (the agent) reads or writes it. There are no storage policies, so
-- signed-in users and anonymous callers have no access. It holds persona greetings only, never a
-- caller's speech or the replies to it. WAV only, 2 MB a file (a greeting sentence is about 0.3 MB).
--
-- Supabase Storage owns storage.buckets; plain Postgres (packages/db schema tests) has no such
-- table, so the insert runs only where it exists.
do $$
begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
    values ('voice-cache', 'voice-cache', false, 2097152, array['audio/wav'])
    on conflict (id) do nothing;
  end if;
end
$$;
