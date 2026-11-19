-- What the last delivery attempt got back, so failures can be read without the sender's logs
-- (dashboard webhook log, runbook). Written only by the webhook sender through the service role.
alter table public.webhook_deliveries
  add column last_status  int,
  add column last_error   text check (length(last_error) <= 500),
  add column delivered_at timestamptz;
