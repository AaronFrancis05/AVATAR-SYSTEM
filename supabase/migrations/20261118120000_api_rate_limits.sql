-- API key check and rate limit in one call (REST v1). The API runs as many short-lived Vercel
-- functions with no shared memory, so the counter lives here: one fixed window per key, and the
-- key lookup, the count and last_used_at cost a single round trip together.

create table public.api_rate_counters (
  key_id       uuid not null references public.api_keys (id) on delete cascade,
  window_start timestamptz not null,
  hits         int not null default 0,
  primary key (key_id, window_start)
);
alter table public.api_rate_counters enable row level security;
revoke all on public.api_rate_counters from anon, authenticated;

-- Returns no row for an unknown or revoked key. The caller compares hits with the limit, so the
-- limit can differ by route or plan without a migration.
create function public.api_authenticate(key_hash_in text, limit_in int default 120, window_s int default 60)
returns table (key_id uuid, org_id uuid, mode text, hits int, limit_per_window int, reset_at timestamptz)
language plpgsql security definer set search_path = ''
as $$
declare
  k record;
  w timestamptz;
  n int;
begin
  select a.id, a.org_id, a.mode into k
  from public.api_keys a where a.key_hash = key_hash_in and a.revoked_at is null;
  if not found then
    return;
  end if;
  w := to_timestamp(floor(extract(epoch from now()) / window_s) * window_s);
  insert into public.api_rate_counters as c (key_id, window_start, hits) values (k.id, w, 1)
  on conflict on constraint api_rate_counters_pkey do update set hits = c.hits + 1
  returning c.hits into n;
  -- At most one write a minute per key for the "last used" column the dashboard shows.
  update public.api_keys a set last_used_at = now()
  where a.id = k.id and (a.last_used_at is null or a.last_used_at < now() - interval '1 minute');
  -- Old windows are dropped now and then rather than by a separate job.
  if random() < 0.01 then
    delete from public.api_rate_counters c where c.window_start < now() - interval '1 hour';
  end if;
  return query select k.id, k.org_id, k.mode, n, limit_in, w + make_interval(secs => window_s);
end;
$$;

revoke execute on function public.api_authenticate(text, int, int) from public, anon, authenticated;
grant execute on function public.api_authenticate(text, int, int) to service_role;
