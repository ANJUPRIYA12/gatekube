#!/usr/bin/env bash
# Demo 4: bad canary -> automatic rollback. AI replies: RECORDED (LLM_MODE=recorded).
# Runs in any cluster that already has Argo Rollouts, Prometheus and the gatekube chart
# (kind in CI, or an EKS session). On AWS this is done for you by .github/workflows/aws-session.yml.
#   IMAGE_REPO=ghcr.io/you/gatekube-api GOOD_TAG=... BAD_TAG=... docs/demos/04-bad-canary.sh
set -euo pipefail
NS="${NS:-gatekube}"; ROLLOUT="${ROLLOUT:-gatekube}"
: "${IMAGE_REPO:?}" "${GOOD_TAG:?}" "${BAD_TAG:?}"
helm upgrade gatekube deploy/helm/gatekube -n "$NS" --reuse-values --set image.tag="$BAD_TAG"
kubectl argo rollouts -n "$NS" get rollout "$ROLLOUT" --watch --no-color &
W=$!
if kubectl argo rollouts -n "$NS" status "$ROLLOUT" --timeout 20m; then
  kill $W; echo "UNEXPECTED: bad release was promoted"; exit 1
fi
kill $W 2>/dev/null || true
echo "== expected: phase Degraded, abort=true, analysis run Failed, all pods on $GOOD_TAG"
kubectl -n "$NS" get rollout "$ROLLOUT" -o jsonpath='{.status.phase} abort={.status.abort}{"\n"}'
kubectl -n "$NS" get analysisrun
