-- audit_events.org_id is `on delete set null`, so deleting an organisation keeps its audit trail
-- (3-year retention, docs/architecture.md) without the link. The append-only trigger refused
-- that update too, which made any audited organisation impossible to delete. It now lets
-- exactly one change through: org_id cleared, every other column unchanged.

create or replace function public.audit_append_only()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if tg_op = 'UPDATE' and old.org_id is not null and new.org_id is null
     and (to_jsonb(new) - 'org_id') = (to_jsonb(old) - 'org_id') then
    return new;
  end if;
  raise exception 'audit_events is append-only' using errcode = 'insufficient_privilege';
end;
$$;
