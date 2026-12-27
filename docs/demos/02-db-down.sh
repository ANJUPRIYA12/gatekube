#!/usr/bin/env bash
# Demo 2: database down. AI replies: none needed (/search) or RECORDED (/ask, LLM_MODE=recorded).
# Uses its OWN throwaway Postgres container, so the shared dev database is never stopped.
#   docs/demos/02-db-down.sh [api-image]
set -euo pipefail
IMAGE="${1:-gatekube-api:dev}"
DB=gk-demo-db; API=gk-demo-api; PORT=18902; PGPORT=55433
trap 'docker rm -f $DB $API >/dev/null 2>&1' EXIT
docker run -d --name $DB -e POSTGRES_USER=gatekube -e POSTGRES_PASSWORD=gatekube -e POSTGRES_DB=gatekube \
  -p $PGPORT:5432 pgvector/pgvector:pg17 >/dev/null
until docker exec $DB pg_isready -U gatekube >/dev/null 2>&1; do sleep 1; done
docker run -d --name $API --network host --memory 512m -e LLM_MODE=recorded \
  -e DATABASE_URL=postgresql://gatekube:gatekube@127.0.0.1:$PGPORT/gatekube "$IMAGE" \
  uvicorn gatekube.api:app --host 127.0.0.1 --port $PORT >/dev/null
for _ in $(seq 60); do curl -sf localhost:$PORT/healthz >/dev/null && break; sleep 2; done
# Empty index tables, so /search answers 200 with no hits (instead of 503 "index not built").
docker exec $API python -c "from gatekube.db.store import Store; from gatekube.settings import get_settings as g; Store(g().database_url, dim=g().embed_dim).migrate()"
probe() {
  echo "healthz: $(curl -s -w ' [%{http_code}]' localhost:$PORT/healthz)"
  echo "readyz : $(curl -s -w ' [%{http_code}]' localhost:$PORT/readyz)"
  echo "search : $(curl -s -w ' [%{http_code}]' "localhost:$PORT/search?q=pod&version=v1.38" | cut -c1-90)"
  echo "ask    : $(curl -s -o /dev/null -w '[%{http_code}]' -X POST localhost:$PORT/ask -H 'content-type: application/json' -d '{"question":"what is a pod","version":"v1.38"}')"
}
echo "== database up";   probe
docker stop $DB >/dev/null
echo "== database DOWN"; probe
docker start $DB >/dev/null; until docker exec $DB pg_isready -U gatekube >/dev/null 2>&1; do sleep 1; done
sleep 3
echo "== database back"; probe
echo "== API container still running? $(docker inspect -f '{{.State.Running}}' $API)"
