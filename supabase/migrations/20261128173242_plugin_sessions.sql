-- LiveKit plugin sessions (FR-DEV-02). A customer's own LiveKit agent drives the avatar; the API
-- records the call as mode 'audio_to_video' (in the schema since 20261117120000) so it is checked,
-- limited and metered like any other. The avatar is still drawn in 3D in the browser, so it is
-- metered as 3D live time, not 2D as the first metering trigger would have it.
create or replace function public.meter_session()
returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.state in ('ended', 'failed') and old.state not in ('ended', 'failed') and coalesce(new.active_seconds, 0) > 0 then
    insert into public.usage_events (org_id, session_id, kind, quantity)
    values (new.org_id, new.id, case when new.mode = '2d' then 'live_seconds_2d' else 'live_seconds_3d' end, new.active_seconds);
  end if;
  return new;
end;
$$;
revoke execute on function public.meter_session() from public, anon, authenticated;
