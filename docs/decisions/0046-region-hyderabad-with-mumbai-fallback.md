# 0046 — Region: Hyderabad (ap-south-2), Mumbai (ap-south-1) as fallback

**Status:** accepted, 2026-12-26

## Context
The brief asks for Hyderabad, or Mumbai if Hyderabad can't be enabled. ap-south-2 is an opt-in
region (must be enabled per account); whether a Free-plan account can enable it was not found.

## Decision
- Both stacks accept only `ap-south-2` or `ap-south-1` (variable validation, tested); the IAM
  role works only there; the workflow's region input offers only these two.
- The workflow checks the region's opt-in status before creating anything.
- List prices for everything used are identical in both regions (Price List API, 2026-12-26),
  so the fallback changes no cost numbers.
- AZs are taken from the region at plan time (2 of those not needing opt-in).

## Consequences
- Switching region is one workflow input; state keys are per session, so nothing to migrate.
