-- The update policies on api_keys and organisations let owners and admins change any column:
-- swap a key's hash, switch it to live, un-revoke it, or set their own plan, data region or
-- platform flag. Dashboard users now update only the columns the dashboard edits (FR-AUTH-02,
-- FR-AUTH-03); servers keep everything through the service role. A column grant does nothing
-- while a table grant stands, so the table grant goes and the columns are granted by name.

revoke update on public.api_keys from authenticated;
grant update (name, revoked_at) on public.api_keys to authenticated;

revoke update on public.organisations from authenticated;
grant update (name, country, billing_email) on public.organisations to authenticated;

-- Revoking is final, for everyone: a rotated or leaked key never comes back (rotate = issue a
-- new key, then revoke the old one).
create function public.api_keys_revoke_final()
returns trigger
language plpgsql set search_path = ''
as $$
begin
  if old.revoked_at is not null and new.revoked_at is distinct from old.revoked_at then
    raise exception 'revoking an API key is final' using errcode = 'check_violation';
  end if;
  return new;
end;
$$;
create trigger api_keys_revoke_final before update of revoked_at on public.api_keys
  for each row execute function public.api_keys_revoke_final();
revoke execute on function public.api_keys_revoke_final() from public, anon, authenticated;
