# Canary demo images

- **good release**: the normal API image, pushed twice with two tags (`good-a`, `good-b`) so the
  second deploy is a real rollout of a new pod template.
- **bad release**: `Dockerfile.bad` = the good image + `fault_app.py`, which wraps the search
  function so ~30 % of /search and /ask requests fail (HTTP 500) and the rest are 1.5 s slower.
  /healthz stays green on purpose.

Build locally:

```bash
docker build -f deploy/canary-demo/Dockerfile.bad --build-arg BASE_IMAGE=gatekube-api:dev \
  -t gatekube-api:bad deploy/canary-demo
```

Expected: Argo Rollouts sends 20 % of traffic (1 of 5 pods) to the bad release, the analysis sees
the error rate / p95 above the thresholds in `deploy/helm/gatekube/values-eks.yaml`, aborts, and
scales the canary away; the stable version keeps serving. All AI replies are recorded
(`LLM_MODE=recorded`).
