-- Batch video rendering (FR-VID-01 to 03, FR-SAF-02; prompt B5, run on Modal per docs/build-plan.md).
-- The API queues a row in video_jobs; infra/modal/video_app.py renders it, stores the MP4 and its
-- captions in the private `videos` bucket, and marks the row completed or failed.

-- Why a job failed, for support and the dashboard. Short, never a caller's data.
alter table public.video_jobs add column error text;

-- video.completed, once, when a job reaches completed or failed (the same event carries both, as
-- session.ended does for ended and failed sessions).
create function public.video_completed_webhook()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.status in ('completed', 'failed') and old.status not in ('completed', 'failed') then
    perform public.queue_webhook(new.org_id, 'video.completed',
      jsonb_build_object('video_id', new.id, 'status', new.status));
  end if;
  return new;
end;
$$;
create trigger video_jobs_webhook after update of status on public.video_jobs
  for each row execute function public.video_completed_webhook();
revoke execute on function public.video_completed_webhook() from public, anon, authenticated;

-- Rendered videos and captions. Private: only the service key reads or writes; customers get
-- short-lived signed links from GET /api/v1/videos/{id}. 200 MB a file (a minute at 720 x 720 is
-- about 10 MB). Deleted after 90 days (video_jobs.delete_after; docs/build-plan.md retention).
do $$
begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
    values ('videos', 'videos', false, 209715200, array['video/mp4', 'text/vtt'])
    on conflict (id) do nothing;
  end if;
end
$$;

-- Wake the renderer when a job is queued. A no-op until pg_net and the Vault secrets exist:
--   video_render_url     https://<workspace>--avatar-video-render-web.modal.run/render
--   video_render_secret  VIDEO_RENDER_TOKEN
create function public.call_video_render(job uuid)
returns void
language plpgsql security definer set search_path = ''
as $$
begin
  return;
end;
$$;
revoke execute on function public.call_video_render(uuid) from public, anon, authenticated;

create function public.video_queued()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  perform public.call_video_render(new.id);
  return new;
end;
$$;
create trigger video_jobs_render after insert on public.video_jobs
  for each row when (new.status = 'queued') execute function public.video_queued();
revoke execute on function public.video_queued() from public, anon, authenticated;

do $outer$
begin
  if not exists (select 1 from pg_available_extensions where name = 'pg_cron')
     or not exists (select 1 from pg_available_extensions where name = 'pg_net') then
    raise notice 'pg_cron or pg_net not available: video render calls not installed';
    return;
  end if;

  create extension if not exists pg_cron;
  create extension if not exists pg_net with schema extensions;

  execute $fn$
    create or replace function public.call_video_render(job uuid)
    returns void
    language plpgsql security definer set search_path = ''
    as $body$
    declare
      target text;
      token text;
    begin
      select decrypted_secret into target from vault.decrypted_secrets where name = 'video_render_url';
      select decrypted_secret into token from vault.decrypted_secrets where name = 'video_render_secret';
      if target is null or token is null then
        return;
      end if;
      perform net.http_post(
        url := target,
        headers := jsonb_build_object('authorization', 'Bearer ' || token, 'content-type', 'application/json'),
        body := jsonb_build_object('job_id', job),
        timeout_milliseconds := 25000);
    end;
    $body$;
  $fn$;
  execute 'revoke execute on function public.call_video_render(uuid) from public, anon, authenticated';

  -- Every 5 minutes: ask again for jobs still queued after 2 minutes (a lost call or a busy
  -- renderer), and fail jobs stuck rendering for an hour (a crashed render; B5 stops at 30 min).
  perform cron.schedule('video-render-sweep', '*/5 * * * *', $sweep$
    update public.video_jobs set status = 'failed', error = 'render timed out'
      where status = 'rendering' and created_at < now() - interval '60 minutes';
    select public.call_video_render(id) from public.video_jobs
      where status = 'queued' and created_at < now() - interval '2 minutes'
      order by created_at limit 5;
  $sweep$);
end
$outer$;
