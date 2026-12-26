#!/usr/bin/env bash
# Local /search load test against the API image in a 512 MB container.
#
# Prerequisites: docker; Postgres with the full index on localhost:5432 (`docker compose up -d db`
# then `uv run gatekube fetch && uv run gatekube index`); the API image (scripts/docker-build.sh).
#
#   loadtest/run-local.sh [image]            # default image gatekube-api:dev
#
# Env knobs: PORT (18080), MEMORY (512m), STAGE_SECONDS (60), RERANK_RATES (0.5,1,2),
#            HYBRID_RATES (5,10,20), K6_IMAGE (grafana/k6:2.4.0), DATABASE_URL.
# Output: eval/results/load-<UTC date>.json and .md (real measurements only).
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
NAME="gk-loadtest-$$"
WORK="$(mktemp -d)"
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true; kill "${SAMPLER:-0}" 2>/dev/null || true' EXIT

echo "== starting $IMAGE with --memory $MEMORY on port $PORT"
docker run -d --name "$NAME" --network host --memory "$MEMORY" --memory-swap "$MEMORY" \
  -e DATABASE_URL="$DATABASE_URL" "$IMAGE" \
  uvicorn gatekube.api:app --host 127.0.0.1 --port "$PORT" --workers 1 >/dev/null
for _ in $(seq 1 90); do curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null && break; sleep 2; done
curl -sf "http://127.0.0.1:$PORT/healthz" >/dev/null || { docker logs "$NAME" | tail -20; exit 1; }
# Warm-up (first requests load ONNX sessions / caches); not counted.
for _ in 1 2 3; do curl -s -o /dev/null "http://127.0.0.1:$PORT/search?q=warm+up&version=v1.38"; done

LOAD_BEFORE="$(cut -d' ' -f1-3 /proc/loadavg)"
# Memory sampler: docker stats (excludes page cache) every 2 s.
( while true; do docker stats --no-stream --format '{{.MemUsage}}' "$NAME" 2>/dev/null | awk '{print $1}'; sleep 2; done ) > "$WORK/mem.txt" &
SAMPLER=$!

run_k6() { # $1 mode  $2 rates  $3 summary name
  docker run --rm --user "$(id -u)" --network host \
    -v "$ROOT/loadtest/k6:/scripts:ro" -v "$WORK:/out" "$K6_IMAGE" run -q \
    -e BASE_URL="http://127.0.0.1:$PORT" -e MODE="$1" -e RATES="$2" \
    -e STAGE_SECONDS="$STAGE_SECONDS" -e SUMMARY_FILE="/out/$3.json" /scripts/search.js || true
}
echo "== k6: mode=hybrid_rerank rates=$RERANK_RATES"
run_k6 hybrid_rerank "$RERANK_RATES" search-hybrid_rerank
echo "== k6: mode=hybrid rates=$HYBRID_RATES"
run_k6 hybrid "$HYBRID_RATES" search-hybrid
kill "$SAMPLER" 2>/dev/null || true

CID="$(docker inspect -f '{{.Id}}' "$NAME")"
PEAK_V1="/sys/fs/cgroup/memory/docker/$CID/memory.max_usage_in_bytes"
PEAK_V2="$(ls /sys/fs/cgroup/system.slice/docker-"$CID".scope/memory.peak 2>/dev/null || true)"
{
  echo "{"
  echo "\"image\": \"$IMAGE\", \"image_id\": \"$(docker inspect -f '{{.Id}}' "$IMAGE")\","
  echo "\"memory_limit\": \"$MEMORY\", \"oom_killed\": $(docker inspect -f '{{.State.OOMKilled}}' "$NAME"),"
  echo "\"container_restarts\": $(docker inspect -f '{{.RestartCount}}' "$NAME"),"
  echo "\"cgroup_peak_bytes_incl_cache\": $(cat "$PEAK_V1" 2>/dev/null || cat "$PEAK_V2" 2>/dev/null || echo null),"
  echo "\"cpu_model\": \"$(lscpu | sed -n 's/^Model name: *//p' | head -1)\", \"host_cpus\": $(nproc),"
  echo "\"host_mem_total_mb\": $(free -m | awk '/^Mem:/{print $2}'),"
  echo "\"docker_version\": \"$(docker version --format '{{.Server.Version}}')\", \"k6_image\": \"$K6_IMAGE\","
  echo "\"host_loadavg_before\": \"$LOAD_BEFORE\", \"host_loadavg_after\": \"$(cut -d' ' -f1-3 /proc/loadavg)\","
  echo "\"kernel\": \"$(uname -r)\", \"stage_seconds\": $STAGE_SECONDS"
  echo "}"
} > "$WORK/machine.json"

CMD="loadtest/run-local.sh $IMAGE (PORT=$PORT MEMORY=$MEMORY STAGE_SECONDS=$STAGE_SECONDS RERANK_RATES=$RERANK_RATES HYBRID_RATES=$HYBRID_RATES)"
python3 "$ROOT/loadtest/report.py" --work "$WORK" --out "$ROOT/eval/results" --command "$CMD"
