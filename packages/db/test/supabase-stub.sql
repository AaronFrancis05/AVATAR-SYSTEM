-- The parts of a Supabase database the migrations rely on, for tests in PGlite (no Docker):
-- the auth schema and auth.uid(), the three API roles, and Supabase's default grants on new
-- objects in public. Not loaded anywhere but tests.
create schema auth;
create table auth.users (id uuid primary key, email text);
-- As Supabase: the signed-in user's id from the request's JWT claims.
create function auth.uid() returns uuid language sql stable
as $$ select nullif(current_setting('request.jwt.claims', true)::jsonb ->> 'sub', '')::uuid $$;

create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;

grant usage on schema public, auth to anon, authenticated, service_role;
grant execute on function auth.uid() to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
