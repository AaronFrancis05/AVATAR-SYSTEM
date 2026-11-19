-- Every minute, ask the API's webhook sender to send what is due (retries; first attempts already
-- go out straight after the API call). Supabase's pg_cron runs the schedule and pg_net makes the
-- call, so nothing else has to stay awake. Vercel's own cron runs only daily on Hobby.
--
-- The target URL and the two secrets live in Supabase Vault, set once per deployment and never
-- in git (docs/runbook.md):
--   webhook_dispatch_url     https://<deployment>/api/internal/webhooks/dispatch
--   webhook_dispatch_secret  WEBHOOK_DISPATCH_SECRET
--   vercel_bypass_secret     Vercel "Protection Bypass for Automation" (preview deployments)
-- Until the URL exists the job does nothing.
--
-- pg_cron and pg_net are not available in the PGlite test database, so this only acts where
-- they are.

do $outer$
begin
  if not exists (select 1 from pg_available_extensions where name = 'pg_cron')
     or not exists (select 1 from pg_available_extensions where name = 'pg_net') then
    raise notice 'pg_cron or pg_net not available: webhook scheduler not installed';
    return;
  end if;

  create extension if not exists pg_cron;
  create extension if not exists pg_net with schema extensions;

  execute $fn$
    create or replace function public.call_webhook_dispatch()
    returns void
    language plpgsql security definer set search_path = ''
    as $body$
    declare
      target text;
      token text;
      bypass text;
    begin
      select decrypted_secret into target from vault.decrypted_secrets where name = 'webhook_dispatch_url';
      select decrypted_secret into token from vault.decrypted_secrets where name = 'webhook_dispatch_secret';
      select decrypted_secret into bypass from vault.decrypted_secrets where name = 'vercel_bypass_secret';
      if target is null or token is null then
        return;
      end if;
      perform net.http_post(
        url := target,
        headers := jsonb_strip_nulls(jsonb_build_object(
          'authorization', 'Bearer ' || token,
          'content-type', 'application/json',
          'x-vercel-protection-bypass', bypass)),
        body := '{}'::jsonb,
        timeout_milliseconds := 25000);
    end;
    $body$;
  $fn$;
  execute 'revoke execute on function public.call_webhook_dispatch() from public, anon, authenticated';

  perform cron.schedule('webhook-dispatch', '* * * * *', 'select public.call_webhook_dispatch()');
end
$outer$;
