# Runbook

## AWS

- Always `--profile avatar-system`. Project account `760660184030`, Region `eu-north-1`. Free plan, $100 credits, expires 2027-05-06. If credits run out, the project must upgrade to continue.
- Sign in again: `aws login --region eu-north-1 --profile avatar-system`
- Check the GPU quota request:
  `aws service-quotas get-requested-service-quota-change --request-id fdf263f8421b4c2bae7aa16510646b0772oEn8Il --profile avatar-system --region eu-north-1`
- Budget `avatar-system-credits` emails at $25, $50 and $75 of gross spend. It ignores credits on purpose, otherwise it would read $0 while the credits drain.
  - **It resets on 1 January**, because AWS anchors annual budgets to the calendar year. In January, lower the thresholds by what was spent in 2026.
  - Alerts can lag by up to a day, so they do not replace stopping instances.
- A forgotten g6.xlarge burns about a fifth of the credits per day. Stop every GPU instance at the end of each day.

## Blender

- The MCP add-on listens on `localhost:9876` only. Never expose it. One client at a time.
- Save the `.blend` before any script run.
