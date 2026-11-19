-- Close what Supabase's security advisor found on the live database after the core schema.
--
-- Supabase grants EXECUTE on every new function in public directly to `authenticated` (not via
-- PUBLIC), so the core schema's `revoke ... from anon, public` left them all callable by any
-- signed-in user at /rest/v1/rpc/<name>. public.audit() could forge audit entries (FR-CNS-05)
-- and public.queue_webhook() could queue webhooks for any organisation. Signed-in users keep only
-- the four helpers the row-level security policies call; the triggers run as the table owner.
revoke execute on all functions in schema public from authenticated;
grant execute on function public.is_member(uuid, text[]), public.is_platform_org(uuid),
  public.writer_roles(), public.admin_roles() to authenticated;
-- Functions added by later migrations start closed; each grant to users is written out by name.
alter default privileges in schema public revoke execute on functions from anon, authenticated, public;

-- A fixed search_path on the three functions that lacked one (advisor lint 0011).
alter function public.writer_roles() set search_path = '';
alter function public.admin_roles() set search_path = '';
alter function public.audit_append_only() set search_path = '';

-- Evaluate auth.uid() once per query, not once per row (advisor lint 0003).
drop policy sign_reviews_own on public.sign_reviews;
create policy sign_reviews_own on public.sign_reviews for all to authenticated
  using (reviewer_id = (select auth.uid())) with check (reviewer_id = (select auth.uid()));
