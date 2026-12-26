from fastapi import FastAPI
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from gatekube import observability as obs
from gatekube.api import create_app
from gatekube.settings import Settings
from tests.test_api import fake_search


def val(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_create_app_exposes_metrics_and_counts_requests():
    c = TestClient(create_app(search_fn=fake_search, load_models=False))
    before = val("http_requests_total", route="/search", status="200")
    assert c.get("/search", params={"q": "x", "version": "v1.38"}).status_code == 200
    r = c.get("/metrics")
    assert r.status_code == 200
    assert "http_request_duration_seconds_bucket" in r.text
    assert val("http_requests_total", route="/search", status="200") == before + 1


def test_unknown_paths_share_one_label():
    c = TestClient(create_app(search_fn=fake_search, load_models=False))
    before = val("http_requests_total", route="unmatched", status="404")
    c.get("/nope/123")
    c.get("/nope/456")
    assert val("http_requests_total", route="unmatched", status="404") == before + 2


def test_fault_injection_returns_500_but_not_on_health():
    app = FastAPI()

    @app.get("/healthz")
    def h():
        return {"status": "ok"}

    @app.get("/search")
    def s():
        return {}

    obs.instrument(app, Settings(fault_error_rate=1.0))
    c = TestClient(app)
    assert c.get("/search").status_code == 500
    assert c.get("/healthz").status_code == 200
    assert c.get("/metrics").status_code == 200


def test_observe_llm_call_counts_calls_and_tokens():
    b_calls = val("llm_calls_total", model="m", purpose="writer", source="fake")
    b_tok = val("llm_tokens_total", model="m", kind="prompt", source="fake")
    obs.observe_llm_call("m", "writer", "fake", prompt_tokens=120, completion_tokens=30)
    assert val("llm_calls_total", model="m", purpose="writer", source="fake") == b_calls + 1
    assert val("llm_tokens_total", model="m", kind="prompt", source="fake") == b_tok + 120


def test_observe_answer_and_search_timer():
    b = val("answers_total", status="refused")
    obs.observe_answer("refused")
    assert val("answers_total", status="refused") == b + 1
    n = val("search_duration_seconds_count", mode="keyword")
    with obs.search_timer("keyword"):
        pass
    assert val("search_duration_seconds_count", mode="keyword") == n + 1


def test_tracing_off_without_endpoint(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert obs.setup_tracing(FastAPI()) is False
