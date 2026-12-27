# 0043 — Canary releases: 20 % first, promoted or rolled back by metrics

**Status:** accepted, 2026-12-26

## Context
The brief: new versions get 20 % of traffic first and roll back automatically if they fail.
A readiness probe only proves the process is up, not that answers are good or fast.

## Decision
- Argo Rollouts (v1.11.0) canary: `setWeight 20` → pause with analysis → 100 %.
- No service mesh / ingress traffic router: with 5 replicas, 20 % = 1 pod. Simpler and free;
  the split is by pod count, which is exact here.
- AnalysisTemplate on Prometheus, canary pods only (`rollouts-pod-template-hash` label):
  5xx share ≤ 2 %, p95 latency ≤ 2.5 s, at least 20 requests per window; 8 measurements every
  30 s; a second failure aborts → Argo scales the canary to 0 and the stable version keeps 100 %.
- Traffic during analysis comes from an in-cluster k6 Job (port-forward would hit one pod).
- The demo's "bad release" is the real image plus a fault wrapper (30 % 500s, +1.5 s), healthy
  `/healthz` — it fails because of user-visible symptoms, which is the point.
- Rollout demos use recorded AI replies, so they never spend Groq budget.

## Alternatives
- Flagger / service mesh: finer traffic control, more moving parts and memory on 2 small nodes.
- Helm `--atomic`: rolls back only on failed readiness, not on error rate or latency.
- The offline quality gate (phase 3) decides whether a release may ship at all; the canary
  catches what only shows under real traffic. Both are kept.

## Consequences
- Needs `/metrics` with per-request status and latency histograms (phase 4/5 contract).
- Thresholds live in `values-eks.yaml`, so they are reviewed like code.
