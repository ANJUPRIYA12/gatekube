# 0034 — Metrics and tracing

**Status:** accepted, 2026-12-27

## Decision
- **prometheus-client** (0.27) in-process; `GET /metrics` on the API; the consumer serves
  `/metrics` on `METRICS_PORT` (9100). Metric names: `http_requests_total{route,status}`,
  `http_request_duration_seconds{route}`, `search_duration_seconds{mode}`,
  `llm_calls_total{model,purpose,source}`, `llm_tokens_total{model,kind,source}`,
  `llm_daily_budget_calls{model,use}`, `answers_total{status}`, `kafka_messages_total{result}`,
  `dlq_messages_total{reason}`, `kafka_consumer_lag{topic,partition}`.
- **Route label = route template** (`/search`), unknown paths → `unmatched`, to bound
  cardinality.
- `instrument(app)` is the only hook in `api.create_app`; the answer layer calls
  `observe_llm_call(...)` and `observe_answer(...)`.
- **OpenTelemetry tracing only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set** (SDK 1.46, OTLP/HTTP
  exporter, FastAPI + psycopg instrumentation 0.67b2). Off by default: no collector is needed
  for the free demo.
- **Fault switch** `FAULT_ERROR_RATE` (default 0): the given share of non-health requests
  return 500. Used only to prove that a bad canary is rolled back.
- Grafana dashboard `deploy/grafana/gatekube.json`: requests, p95, error rate, search p95,
  answers/refusal rate, Groq calls vs the 40/day demo budget, tokens/min, Kafka lag, outcomes,
  DLQ. All 15 PromQL expressions (incl. the canary analysis) pass `promtool check rules`.

## Alternatives
OpenTelemetry metrics instead of prometheus-client: one SDK for both, but more setup and the
Argo analysis reads Prometheus anyway.

## Consequences
Metrics are per process: the API runs one uvicorn worker per pod (multi-worker would need
prometheus multiprocess mode).
