-- Rate limits for the sign-in, sign-up, reset and MFA screens (FR-AUTH-01, NFR-SEC). Supabase
-- limits auth calls per IP, but ours come from Vercel's servers, so every user would share one
-- limit. The web app counts per client IP and per email itself, here, across its many functions.
--
-- Privacy (GDPR art. 5(1)(c) and (e), Uganda DPPA s. 3): the bucket is an HMAC of the IP or email
-- made by the app with a server-side key, never the value itself, and rows go after an hour.

create table public.auth_rate_counters (
  bucket       text not null check (bucket ~ '^[0-9a-f]{64}$'),
  window_start timestamptz not null,
  hits         int not null default 0,
  primary key (bucket, window_start)
);
alter table public.auth_rate_counters enable row level security;
revoke all on public.auth_rate_counters from anon, authenticated;

-- Counts one attempt and returns the count in the current window; the caller compares it with
-- its limit, so limits can change per screen without a migration.
create function public.auth_rate_hit(bucket_in text, window_s int default 900)
returns int
language plpgsql security definer set search_path = ''
as $$
declare
  w timestamptz;
  n int;
begin
  if bucket_in !~ '^[0-9a-f]{64}$' or window_s < 1 or window_s > 3600 then
    raise exception 'invalid rate bucket or window';
  end if;
  w := to_timestamp(floor(extract(epoch from now()) / window_s) * window_s);
  insert into public.auth_rate_counters as c (bucket, window_start, hits) values (bucket_in, w, 1)
  on conflict on constraint auth_rate_counters_pkey do update set hits = c.hits + 1
  returning c.hits into n;
  if random() < 0.02 then
    delete from public.auth_rate_counters c where c.window_start < now() - interval '1 hour';
  end if;
  return n;
end;
$$;

revoke execute on function public.auth_rate_hit(text, int) from public, anon, authenticated;
grant execute on function public.auth_rate_hit(text, int) to service_role;
