#!/usr/bin/env bash
# End-to-end test of the whole system in a throwaway kind cluster.
# Used by .github/workflows/kind-e2e.yml; also runs locally.
#
#   scripts/kind-e2e.sh            # all stages
#   STAGES="up smoke kafka" scripts/kind-e2e.sh
#
# Env: IMAGE (default gatekube-api:ci, must exist locally), SKIP_ROLLOUTS=1 (plain Deployment,
# no canary stage), KIND_CONFIG, EXTRA_VALUES (extra -f file), PRELOAD_IMAGES (space-separated
# images to `kind load` instead of letting the node pull them), KEEP_CLUSTER=1.
# The model client is the fake one (LLM_MODE=fake); no secrets are needed.
set -euo pipefail

CLUSTER=${CLUSTER:-gatekube}
REL=gk
NS=gatekube
CHART=deploy/helm/gatekube
IMAGE=${IMAGE:-gatekube-api:ci}
ROLLOUTS_VERSION=${ROLLOUTS_VERSION:-v1.11.0}
STAGES=${STAGES:-"up smoke kafka canary"}
PAGE=concepts/policy/resource-quotas.md
TO_COMMIT=d3368b30f2f5518ecbeaaaf27d0b464d94d87d3d   # see config/sources-ci.yaml
API=svc/$REL-gatekube-api
CONSUMER=deploy/$REL-gatekube-consumer

log() { printf '\n=== %s ===\n' "$*"; }
k() { kubectl -n "$NS" "$@"; }
gk() { k exec "$CONSUMER" -- gatekube "$@" 2>/dev/null; }
metric() {  # metric <prometheus sample prefix>  -> value from the consumer's /metrics (0 if absent)
  k exec "$CONSUMER" -- python -c "
import sys, urllib.request
t = urllib.request.urlopen('http://127.0.0.1:9100/metrics').read().decode()
v = [float(l.rsplit(' ', 1)[1]) for l in t.splitlines() if l.startswith(sys.argv[1])]
print(int(sum(v)))" "$1"
}
wait_metric() {  # wait_metric <seconds> <sample prefix> <at least>
  local n
  for _ in $(seq $(( $1 / 2 ))); do
    n=$(metric "$2" 2>/dev/null || echo 0)
    [ "${n:-0}" -ge "$3" ] && { echo "ok: $2 = $n"; return 0; }
    sleep 2
  done
  echo "TIMEOUT waiting for $2 >= $3"; return 1
}
api_get() { k exec "$CONSUMER" -- python -c "
import sys, urllib.request, urllib.error
try:
    r = urllib.request.urlopen('http://$REL-gatekube-api' + sys.argv[1], timeout=10); print(r.status, r.read().decode()[:400])
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode()[:200])" "$1"; }

values_args() {
  local a=(-f "$CHART/values-kind.yaml" --set "image.repository=${IMAGE%:*}" --set "image.tag=${IMAGE##*:}")
  [ "${SKIP_ROLLOUTS:-0}" = 1 ] || a+=(-f "$CHART/values-rollout.yaml")
  [ -n "${EXTRA_VALUES:-}" ] && a+=(-f "$EXTRA_VALUES")
  echo "${a[@]}"
}

stage_up() {
  log "kind cluster"
  kind get clusters | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" ${KIND_CONFIG:+--config "$KIND_CONFIG"} --wait 120s
  kind load docker-image "$IMAGE" --name "$CLUSTER"
  for img in ${PRELOAD_IMAGES:-}; do kind load docker-image "$img" --name "$CLUSTER"; done

  log "Prometheus"
  kubectl apply -f deploy/kind/prometheus.yaml
  if [ "${SKIP_ROLLOUTS:-0}" != 1 ]; then
    log "Argo Rollouts $ROLLOUTS_VERSION"
    kubectl create namespace argo-rollouts --dry-run=client -o yaml | kubectl apply -f -
    # --server-side: the CRDs are too big for client-side apply's last-applied annotation (256 KiB).
    kubectl apply --server-side -n argo-rollouts -f "https://github.com/argoproj/argo-rollouts/releases/download/$ROLLOUTS_VERSION/install.yaml"
    kubectl -n argo-rollouts rollout status deploy/argo-rollouts --timeout=180s
  fi
  kubectl -n monitoring rollout status deploy/prometheus --timeout=180s

  log "secret (random demo password, never printed)"
  kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -
  if ! k get secret gatekube-secrets >/dev/null 2>&1; then
    pw=$(head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9')
    k create secret generic gatekube-secrets \
      --from-literal=POSTGRES_PASSWORD="$pw" \
      --from-literal=DATABASE_URL="postgresql://gatekube:$pw@$REL-gatekube-postgres:5432/gatekube" >/dev/null
  fi

  log "helm install (index job runs as a post-install hook)"
  # shellcheck disable=SC2046
  # Helm 4's --wait watcher can't read an Argo Rollout's status (it stays "Unknown" until the
  # timeout), so Helm waits only for the hooks (the index job) and we wait for the API ourselves.
  helm upgrade --install "$REL" "$CHART" -n "$NS" $(values_args) --wait=hookOnly --timeout 20m
  wait_api_ready
  k get pods -o wide
  k logs job/$REL-gatekube-index --tail=25 || true
}

wait_api_ready() { # Deployment (rollout off) or Argo Rollout reaching Healthy
  if k get rollout "$REL-gatekube-api" >/dev/null 2>&1; then
    for _ in $(seq 120); do
      phase=$(k get rollout "$REL-gatekube-api" -o jsonpath='{.status.phase}')
      [ "$phase" = Healthy ] && { echo "rollout Healthy"; return 0; }
      sleep 5
    done
    echo "rollout not Healthy after 10m (phase=$phase)"; return 1
  fi
  k rollout status "deploy/$REL-gatekube-api" --timeout=600s
}

stage_smoke() {
  log "smoke: /healthz, /search, /metrics"
  k rollout status "$CONSUMER" --timeout=300s
  for _ in $(seq 60); do out=$(api_get /healthz || true); [[ $out == 200* ]] && break; sleep 5; done
  echo "$out"; [[ $out == 200* ]]
  out=$(api_get "/search?q=resource+quota+count+pods&version=v1.38"); echo "$out"
  [[ $out == 200* ]] && [[ $out == *resource-quotas* ]]
  out=$(api_get /metrics); [[ $out == 200* ]] && echo "metrics ok"
}

stage_kafka() {
  log "Kafka: apply one real update"
  before=$(gk db-digest --page "$PAGE"); echo "before: $before"
  gk poll --version v1.38 --to-commit "$TO_COMMIT"
  wait_metric 180 'kafka_messages_total{result="applied"}' 1
  after=$(gk db-digest --page "$PAGE"); echo "after:  $after"
  [ "$(jq -r .digest <<<"$before")" != "$(jq -r .digest <<<"$after")" ] || { echo "digest unchanged"; exit 1; }

  log "Kafka: replay the same update -> nothing changes"
  gk poll --version v1.38 --to-commit "$TO_COMMIT"
  wait_metric 120 'kafka_messages_total{result="duplicate"}' 1
  again=$(gk db-digest --page "$PAGE"); echo "again:  $again"
  [ "$after" = "$again" ] || { echo "replay changed the database"; exit 1; }

  log "Kafka: poison message -> DLQ at once"
  gk publish-raw '{not json'
  wait_metric 120 'dlq_messages_total{reason="permanent"}' 1

  log "Kafka: always-failing update -> 3 attempts -> DLQ"
  gk send-update --version v1.38 --page "$PAGE" --to-commit "$TO_COMMIT" \
    --content-sha ffffffffffffffffffffffffffffffffffffffff
  wait_metric 180 'dlq_messages_total{reason="max_attempts"}' 1
  gk dlq-list --wait 5
  [ "$(gk db-digest --page "$PAGE")" = "$again" ] || { echo "failed update changed the database"; exit 1; }
  k exec "$CONSUMER" -- python -c "import urllib.request;print('\n'.join(l for l in urllib.request.urlopen('http://127.0.0.1:9100/metrics').read().decode().splitlines() if l.startswith(('kafka_','dlq_'))))"
}

stage_canary() {
  [ "${SKIP_ROLLOUTS:-0}" = 1 ] && { echo "canary skipped (SKIP_ROLLOUTS=1)"; return 0; }
  log "Canary: deploy an image tag that answers 500"
  bad="${IMAGE%:*}:bad"
  printf 'FROM %s\nENV FAULT_ERROR_RATE=1.0\n' "$IMAGE" | docker build -q -t "$bad" -
  kind load docker-image "$bad" --name "$CLUSTER"
  stable_img=$(k get rollout $REL-gatekube-api -o jsonpath='{.spec.template.spec.containers[0].image}')

  k delete pod traffic --ignore-not-found >/dev/null
  k run traffic --image="$IMAGE" --image-pull-policy=Never --restart=Never --command -- python -c "
import time, urllib.request, urllib.error
while True:
    try: urllib.request.urlopen('http://$REL-gatekube-api/search?q=pod+quota&version=v1.38&mode=keyword', timeout=5)
    except Exception: pass
    time.sleep(0.2)"
  # shellcheck disable=SC2046
  helm upgrade "$REL" "$CHART" -n "$NS" $(values_args) --set image.tag=bad --timeout 5m
  for _ in $(seq 300); do
    phase=$(k get rollout $REL-gatekube-api -o jsonpath='{.status.phase}')
    abort=$(k get rollout $REL-gatekube-api -o jsonpath='{.status.abort}')
    [ "$abort" = true ] && break
    sleep 2
  done
  k get rollout $REL-gatekube-api -o wide || true
  k get analysisrun -o wide || true
  k get analysisrun -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{range .status.metricResults[*]}  {.name}: {.phase} {.measurements[*].value}{"\n"}{end}{end}'
  [ "$abort" = true ] || { echo "rollout was NOT aborted (phase=$phase)"; exit 1; }
  echo "rollout aborted (phase=$phase) -> traffic back on stable $stable_img"
  sleep 10
  out=$(api_get "/search?q=pod&version=v1.38&mode=keyword"); echo "$out"; [[ $out == 200* ]]
  k get pods -l app.kubernetes.io/component=api -o custom-columns=NAME:.metadata.name,IMAGE:.spec.containers[0].image,READY:.status.containerStatuses[0].ready
  k delete pod traffic --ignore-not-found >/dev/null
}

for s in $STAGES; do "stage_$s"; done
log "PASS: $STAGES"
[ "${KEEP_CLUSTER:-1}" = 1 ] || kind delete cluster --name "$CLUSTER"
