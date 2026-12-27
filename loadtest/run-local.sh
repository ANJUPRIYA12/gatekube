#!/usr/bin/env bash
# Local /search load test against the API image in a 512 MB container.
#
# Prerequisites: docker; Postgres with the full index on localhost:5432 (`docker compose up -d db`
# then `uv run gatekube fetch && uv run gatekube index`); the API image (scripts/docker-build.sh).
#
#   loadtest/run-local.sh [image]            # default image gatekube-api:dev
#
# Each search mode runs against a FRESH container, so a crash in one mode cannot spoil the next.
# Env knobs: PORT (18080), MEMORY (512m), STAGE_SECONDS (60), RERANK_RATES (0.5,1,2),
#            HYBRID_RATES (5,10,20), K6_IMAGE (grafana/k6:2.4.0), DATABASE_URL,
#            LABEL (optional, e.g. "pre-fix": added to the file name and the report banner).
# Output: eval/results/load-<UTC date>[-LABEL].json and .md (real measurements only).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${1:-gatekube-api:dev}"
PORT="${PORT:-18080}"
MEMORY="${MEMORY:-512m}"
STAGE_SECONDS="${STAGE_SECONDS:-60}"
RERANK_RATES="${RERANK_RATES:-0.5,1,2}"
HYBRID_RATES="${HYBRID_RATES:-5,10,20}"
K6_IMAGE="${K6_IMAGE:-grafana/k6:2.4.0}"
DATABASE_URL="${DATABASE_URL:-postgresql://gatekube:gatekube@localhost:5432/gatekube}"
LABEL="${LABEL:-}"
NAME="gk-loadtest-$$"
WORK="$(mktemp -d)"
SAMPLER=0
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; kill "$SAMPLER" 2>/dev/null || true; }
trap cleanup EXIT

start_api() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d --name "$NAME" --network host --memory "$MEMORY" --memory-swap "$MEMORY" \
    -e DATABASE_URL="$DATABASE_URL" "$IMAGE" \
    uvicorn gatekube.api:app --host 127.0.0.1 --port "$PORT" --workers 1 >/dev/null
  for _ in $(seq 1 90); do curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null && break; sleep 2; done
  curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null || { docker logs "$NAME" | tail -20; exit 1; }
  # Warm-up (first requests load ONNX sessions / caches); not counted.
  for _ in 1 2 3; do curl -s -o /dev/null "http://127.0.0.1:$PORT/search?q=warm+up&version=v1.38"; done
}

run_mode() { # $1 mode  $2 rates
  local mode="$1" rates="$2"
  echo "== mode=$mode rates=$rates (fresh container)"
  start_api
  ( while true; do docker stats --no-stream --format '{{.MemUsage}}' "$NAME" 2>/dev/null | awk '{print $1}'; sleep 2; done ) > "$WORK/mem-$mode.txt" &
  SAMPLER=$!
  docker run --rm --user "$(id -u)" --network host \
    -v "$ROOT/loadtest/k6:/scripts:ro" -v "$WORK:/out" "$K6_IMAGE" run -q \
    -e BASE_URL="http://127.0.0.1:$PORT" -e MODE="$mode" -e RATES="$rates" \
    -e STAGE_SECONDS="$STAGE_SECONDS" -e SUMMARY_FILE="/out/search-$mode.json" /scripts/search.js || true
  kill "$SAMPLER" 2>/dev/null || true
  local cid; cid="$(docker inspect -f '{{.Id}}' "$NAME")"
  local peak
  peak="$(cat "/sys/fs/cgroup/memory/docker/$cid/memory.max_usage_in_bytes" 2>/dev/null \
    || cat "/sys/fs/cgroup/system.slice/docker-$cid.scope/memory.peak" 2>/dev/null || echo null)"
  docker logs "$NAME" 2>&1 | grep -E '^[A-Za-z_.]+(Error|Exception|Warning)(:|$)' | sort | uniq -c | sort -rn | head -5 > "$WORK/errors-$mode.txt" || true
  printf '{"oom_killed": %s, "running_at_end": %s, "exit_code": %s, "cgroup_peak_bytes_incl_cache": %s}\n' \
    "$(docker inspect -f '{{.State.OOMKilled}}' "$NAME")" "$(docker inspect -f '{{.State.Running}}' "$NAME")" \
    "$(docker inspect -f '{{.State.ExitCode}}' "$NAME")" "$peak" > "$WORK/container-$mode.json"
}

LOAD_BEFORE="$(cut -d' ' -f1-3 /proc/loadavg)"
run_mode hybrid_rerank "$RERANK_RATES"
run_mode hybrid "$HYBRID_RATES"

cat > "$WORK/machine.json" <<JSON
{"image": "$IMAGE", "image_id": "$(docker inspect -f '{{.Id}}' "$IMAGE")",
 "memory_limit": "$MEMORY", "workers": 1,
 "cpu_model": "$(lscpu | sed -n 's/^Model name: *//p' | head -1)", "host_cpus": $(nproc),
 "host_mem_total_mb": $(free -m | awk '/^Mem:/{print $2}'),
 "docker_version": "$(docker version --format '{{.Server.Version}}')", "k6_image": "$K6_IMAGE",
 "host_loadavg_before": "$LOAD_BEFORE", "host_loadavg_after": "$(cut -d' ' -f1-3 /proc/loadavg)",
 "kernel": "$(uname -r)", "stage_seconds": $STAGE_SECONDS}
JSON

CMD="LABEL=$LABEL loadtest/run-local.sh $IMAGE (PORT=$PORT MEMORY=$MEMORY STAGE_SECONDS=$STAGE_SECONDS RERANK_RATES=$RERANK_RATES HYBRID_RATES=$HYBRID_RATES)"
python3 "$ROOT/loadtest/report.py" --work "$WORK" --out "$ROOT/eval/results" --command "$CMD" --label "$LABEL"
