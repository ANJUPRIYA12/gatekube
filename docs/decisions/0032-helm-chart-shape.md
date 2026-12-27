# 0032 — Helm chart shape

**Status:** accepted, 2026-12-27

## Decision
One chart, `deploy/helm/gatekube`, used by kind (phase 4) and EKS (phase 5):
- **API**: a `Deployment` by default; with `rollout.enabled=true` the same pod template is
  rendered as an Argo Rollouts `Rollout` with canary steps `setWeight 20 → pause → analysis →
  setWeight 100`. The `AnalysisTemplate` queries Prometheus for the **canary pods only**
  (`rollouts_pod_template_hash` = latest hash): 5xx share on `/search|/ask` ≤ `errorRateMax`
  (0.05) and p95 latency ≤ `p95LatencySecondsMax` (2 s). A failed analysis aborts the rollout:
  the canary is scaled down and all traffic stays on the stable version.
- **Consumer** Deployment (1 replica; exposes `/metrics` on 9100), **poller** CronJob
  (`concurrencyPolicy: Forbid`), **index** Job as a `post-install` hook (optionally
  `post-upgrade`) that runs `gatekube fetch && gatekube index` (idempotent).
- **Secrets are never in values**: the chart references an existing Secret
  (`DATABASE_URL`, optional `GROQ_API_KEY`, `POSTGRES_PASSWORD` for the demo database).
- Non-secret settings go through a ConfigMap (`config:` map → env); pods roll when it changes.
- Optional in-cluster **Postgres (pgvector)** and **single-node KRaft Kafka** for kind/demos;
  real deployments point `DATABASE_URL` / `kafka.bootstrap` at external services.
- Resources sized for the 512 Mi API measured in phase 1; **no HorizontalPodAutoscaler**
  (brief: no automatic growth). Optional `ServiceMonitor`.
- Values files: `values.yaml` (defaults), `values-kind.yaml`, `values-rollout.yaml` (layer);
  `values-eks.yaml` is left to phase 5 (`kafka.bootstrap`, image registry, `existingSecret`).

## Alternatives
- Separate charts per component: more release plumbing for a three-workload app.
- Third-party Postgres/Kafka sub-charts: heavier and another dependency to track;
  two small StatefulSets are enough for a throwaway cluster.

## Consequences
`helm lint --strict` and `helm template` pass for default, kind and kind+rollout values.
