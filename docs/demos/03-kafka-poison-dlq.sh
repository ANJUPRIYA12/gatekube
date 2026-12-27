#!/usr/bin/env bash
# Demo 3: Kafka page updates. A valid update applied twice changes the database once; a poison
# (malformed) message goes to the DLQ at once; an update that always fails goes to the DLQ after
# 3 attempts and changes nothing. AI replies: none (indexing only).
# Needs: `docker compose up -d db kafka`, the full index (`gatekube fetch && gatekube index`).
#   docs/demos/03-kafka-poison-dlq.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
PAGE="${PAGE:-concepts/workloads/pods/_index.md}"
VERSION=v1.38
TO_COMMIT=$(python3 -c "import yaml;print(next(v['commit'] for v in yaml.safe_load(open('config/sources.yaml'))['sources'] if v['version']=='$VERSION'))")
gk() { uv run --quiet gatekube "$@"; }
consume() { gk consume --idle-exit "${1:-8}" 2>&1 | grep -vE '^\s*$' | tail -n 4; }

echo "== page $VERSION/$PAGE at $TO_COMMIT"
before=$(gk db-digest --version $VERSION --page "$PAGE"); echo "before:          $before"

echo "== 1. valid update (same content as indexed) -> applied, nothing re-embedded"
gk send-update --version $VERSION --page "$PAGE" --to-commit "$TO_COMMIT"; consume
after=$(gk db-digest --version $VERSION --page "$PAGE"); echo "after:           $after"

echo "== 2. the same update again -> duplicate, database unchanged"
gk send-update --version $VERSION --page "$PAGE" --to-commit "$TO_COMMIT"; consume
again=$(gk db-digest --version $VERSION --page "$PAGE"); echo "again:           $again"
[ "$after" = "$again" ] && echo "replay changed nothing: yes" || { echo "REPLAY CHANGED THE DB"; exit 1; }

echo "== 3. poison message (not JSON) -> DLQ at once (no retries: it can never succeed)"
gk publish-raw '{not json'; consume

echo "== 4. update whose content hash never matches -> 3 attempts -> DLQ"
gk send-update --version $VERSION --page "$PAGE" --to-commit "$TO_COMMIT" \
  --content-sha ffffffffffffffffffffffffffffffffffffffff
consume 15
final=$(gk db-digest --version $VERSION --page "$PAGE"); echo "after failures:  $final"
[ "$final" = "$again" ] && echo "failed messages changed nothing: yes" || { echo "DB CHANGED"; exit 1; }

echo "== DLQ contents"
gk dlq-list --wait 5
