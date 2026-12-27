# 0033 — The whole system in kind inside GitHub Actions

**Status:** accepted, 2026-12-27

## Decision
`.github/workflows/kind-e2e.yml` (manual, and on PRs touching deploy/, updates/, the
Dockerfile) runs `scripts/kind-e2e.sh`, which can also run locally:
1. kind cluster, `kind load` of the image built in the job, minimal Prometheus
   (`deploy/kind/prometheus.yaml`), Argo Rollouts (official `install.yaml`).
2. Random demo DB password in a Secret (never printed); `helm install` with values-kind.yaml.
3. **Small index:** `config/sources-ci.yaml` pins v1.38 one commit **before** a real docs fix
   (d3368b30, `count.pods` → `count/pods` in resource-quotas.md) and `INDEX_PAGE_GLOBS` keeps
   ~21 pages (258 sections), so the job stays fast and the update below is real.
4. Smoke: `/healthz`, `/search`, `/metrics`.
5. Kafka path: `gatekube poll --to-commit d3368b30` → exactly one message → DB digest of
   the page changes; same poll again → `duplicate`, digest identical; poison message → DLQ;
   update with a wrong content hash → 3 attempts → DLQ, DB unchanged.
6. Canary: build `gatekube-api:bad` (`FAULT_ERROR_RATE=1.0`), `helm upgrade` to it with a
   traffic pod running; the Rollout must reach `abort=true` and the stable pods keep serving.
- `LLM_MODE=fake`; no secrets exist in this workflow.

## Alternatives
k3d / minikube (similar); a hosted cluster (costs money, not throwaway).

## Consequences
A deliberately broken release is shown to roll back automatically before phase 5 spends any
AWS credit. The sandbox used to build this could not run kind (see the phase 4 report); the
compose-based rehearsal of the same Kafka steps passed there.
