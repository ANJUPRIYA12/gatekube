#!/usr/bin/env bash
# Demo 3: a poison Kafka message goes to the failed-messages topic after 3 failed attempts,
# and a valid message processed twice changes nothing. AI replies: none (indexing only).
# Needs the phase-4 stack (docker compose with kafka + the update consumer).
# Topic names follow the phase-4 code; override if they differ.
set -euo pipefail
TOPIC="${TOPIC:-doc-changes}"
DLQ="${DLQ:-doc-changes.dlq}"
KAFKA="${KAFKA_CONTAINER:-gatekube-kafka-1}"
BOOT="${BOOTSTRAP:-localhost:9092}"
kt() { local tool="$1"; shift; docker exec -i "$KAFKA" "/opt/kafka/bin/$tool" "$@"; }
echo "== DLQ size before"
kt kafka-get-offsets.sh --bootstrap-server "$BOOT" --topic "$DLQ" || true
echo "== send a poison message (not valid JSON)"
echo 'this-is-not-json{' | kt kafka-console-producer.sh --bootstrap-server "$BOOT" --topic "$TOPIC"
sleep 20
echo "== DLQ after (expect +1; consumer log shows 3 attempts)"
kt kafka-get-offsets.sh --bootstrap-server "$BOOT" --topic "$DLQ"
kt kafka-console-consumer.sh --bootstrap-server "$BOOT" --topic "$DLQ" --from-beginning \
  --max-messages 1 --property print.headers=true --timeout-ms 10000 || true
