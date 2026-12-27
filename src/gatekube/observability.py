"""Prometheus metrics, optional OpenTelemetry tracing, and a fault switch for canary demos.

Hook-in points:
- `instrument(app)` -- called once in `api.create_app`: request metrics, `/metrics`, tracing.
- `observe_llm_call(...)`, `observe_answer(...)` -- for the answering layer.
- `search_timer(mode)` -- wraps the search function.
- `start_metrics_server(port)` -- for non-HTTP workers (Kafka consumer).
"""

from __future__ import annotations

import logging
import os
import random
import time
from contextlib import contextmanager

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    start_http_server,
)

log = logging.getLogger(__name__)

_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30)

HTTP_REQUESTS = Counter("http_requests", "HTTP requests", ["route", "status"])
HTTP_DURATION = Histogram(
    "http_request_duration_seconds", "HTTP request latency", ["route"], buckets=_LATENCY_BUCKETS
)
SEARCH_DURATION = Histogram(
    "search_duration_seconds", "Search latency by mode", ["mode"], buckets=_LATENCY_BUCKETS
)
LLM_CALLS = Counter("llm_calls", "LLM calls", ["model", "purpose", "source"])
LLM_TOKENS = Counter("llm_tokens", "LLM tokens", ["model", "kind", "source"])
LLM_DAILY_BUDGET = Gauge("llm_daily_budget_calls", "Daily call budget per model", ["model", "use"])
ANSWERS = Counter("answers", "Answers by status", ["status"])
KAFKA_MESSAGES = Counter("kafka_messages", "Update messages handled", ["result"])
DLQ_MESSAGES = Counter("dlq_messages", "Messages sent to the dead-letter topic", ["reason"])
KAFKA_LAG = Gauge("kafka_consumer_lag", "Messages not yet consumed", ["topic", "partition"])

_SKIP_FAULTS = ("/healthz", "/readyz", "/metrics")  # probes must pass on a faulty canary


def observe_llm_call(
    model: str,
    purpose: str,
    source: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> None:
    """Count one model call.

    purpose: writer|checker|backup_writer; source: groq|fake|recorded|cache.
    """
    LLM_CALLS.labels(model=model, purpose=purpose, source=source).inc()
    if prompt_tokens:
        LLM_TOKENS.labels(model=model, kind="prompt", source=source).inc(prompt_tokens)
    if completion_tokens:
        LLM_TOKENS.labels(model=model, kind="completion", source=source).inc(completion_tokens)


def observe_answer(status: str) -> None:
    ANSWERS.labels(status=status).inc()


@contextmanager
def search_timer(mode: str):
    t0 = time.perf_counter()
    try:
        yield
    finally:
        SEARCH_DURATION.labels(mode=mode).observe(time.perf_counter() - t0)


def start_metrics_server(port: int) -> None:
    start_http_server(port)


def setup_tracing(app, instrument_db: bool = True) -> bool:
    """Enable OpenTelemetry only when OTEL_EXPORTER_OTLP_ENDPOINT is set."""
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    service = os.environ.get("OTEL_SERVICE_NAME", "gatekube-api")
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))  # reads OTEL_* env
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,metrics")
    if instrument_db:
        from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor

        PsycopgInstrumentor().instrument()
    log.info("OpenTelemetry tracing on (service %s)", service)
    return True


def instrument(app, settings=None) -> None:
    """Request metrics middleware, GET /metrics, optional tracing and fault injection."""
    from fastapi import Request
    from fastapi.responses import JSONResponse, Response

    if settings is None:
        from gatekube.settings import get_settings

        settings = get_settings()
    fault_rate = float(settings.fault_error_rate)
    if fault_rate > 0:
        log.warning("FAULT INJECTION ON: %.0f%% of requests return 500", fault_rate * 100)
    for model in {settings.writer_model, settings.checker_model, settings.backup_writer_model}:
        LLM_DAILY_BUDGET.labels(model=model, use="demo").set(settings.llm_daily_budget_demo)
        LLM_DAILY_BUDGET.labels(model=model, use="tests").set(settings.llm_daily_budget_tests)

    @app.middleware("http")
    async def _metrics(request: Request, call_next):
        t0 = time.perf_counter()
        if fault_rate > 0 and request.url.path not in _SKIP_FAULTS and random.random() < fault_rate:  # noqa: S311
            response = JSONResponse({"detail": "injected fault"}, status_code=500)
            route = request.url.path if request.url.path in ("/search", "/ask") else "unmatched"
        else:
            response = await call_next(request)
            r = request.scope.get("route")
            route = getattr(r, "path", None) or "unmatched"
        HTTP_REQUESTS.labels(route=route, status=str(response.status_code)).inc()
        HTTP_DURATION.labels(route=route).observe(time.perf_counter() - t0)
        return response

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    setup_tracing(app)
