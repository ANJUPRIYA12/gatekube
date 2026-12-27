# 0042 — Budget alerts exist before any other resource, and they ignore credits

**Status:** accepted, 2026-12-26

## Context
On the Free plan the $100 credit pays the bill, so "amount due" stays at $0 until the credit is
gone — and then the account is closed (Free plan rules; UNVERIFIED details in docs/aws.md).
An alert on the amount due would therefore fire too late.

## Decision
- `infra/terraform/bootstrap/budget.tf` is applied first, alone (`-target`).
- Two COST budgets with `include_credit = false` and `include_refund = false`: monthly $15 and
  whole-project $30 (Dec 2026 – Jun 2027). Email alerts at 50 / 80 / 100 % actual, plus 100 %
  forecast on the monthly one.
- Budgets without actions cost $0 (Price List, AWSBudgets offer).
- An offline Terraform test fails if credits are ever included.

## Alternatives
- Budget actions that stop resources automatically: cost $0.10/day each after the first two and
  need extra IAM; the session design already destroys everything.
- Cost Explorer queries in the nightly job: $0.01 per request; the resource listing is free.

## Consequences
- Alerts arrive by email with a delay of hours (AWS billing data lag) — they are the last line,
  after the teardown job and the reaper.
