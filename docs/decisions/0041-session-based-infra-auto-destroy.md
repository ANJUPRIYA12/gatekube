# 0041 — Infrastructure lives for one session (≤ 4 h) and is always destroyed

**Status:** accepted, 2026-12-26

## Context
A cluster left running costs ≈ $0.33/h (≈ $8/day). The brief: sessions of up to 4 hours,
destroyed automatically, a nightly check for leftovers.

## Decision
- One GitHub Actions run = one session: `prepare` (free: images, index dump) → `session`
  (apply, deploy, demos) → `teardown` (`if: always()`, separate job, own 40-min limit).
- `session` job `timeout-minutes: 190`; with teardown ≤ 40 min the paid time stays < 4 h even
  when the session times out.
- Terraform state per session in S3 (`sessions/<run id>.tfstate`) with S3-native locking.
- Every resource carries `session-id` and `session-expires-at` (now + 4 h). An hourly reaper
  destroys any session past its expiry (Terraform first, direct API deletion as fallback).
- A nightly job lists all billable resource types in both regions and fails if anything is
  left. It deletes only `project=gatekube` resources; everything else is reported only.
- Concurrency group `aws-session`: one session at a time; the guard step refuses to start if a
  gatekube cluster exists.
- Expensive preparation (image builds, indexing ~4 min on CPU) happens before `terraform apply`.

## Alternatives
- A long-lived cluster: simpler, but ≈ $240/month.
- AWS-side TTL (Lambda / EventBridge sweeper): runs even if GitHub is down, but it is one more
  paid, deployed thing to keep and clean up; the GitHub reaper costs nothing.

## Consequences
- Every demo starts from zero: ~15–20 min of cluster creation per session.
- Two independent clean-up paths (teardown job, reaper) plus budget emails.
