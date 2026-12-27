from fastapi.testclient import TestClient

from gatekube.api import create_app
from gatekube.types import Hit
from tests.helpers import sec


def fake_search(query, version, mode):
    return [Hit(sec(version, anchor=f"a{i}", text=f"t{i}"), 1.0 - i / 10, mode) for i in range(5)]


def client():
    return TestClient(create_app(search_fn=fake_search, load_models=False))


def test_healthz():
    assert client().get("/healthz").json() == {"status": "ok"}


def test_unknown_version_422():
    r = client().get("/search", params={"q": "x", "version": "v1.99"})
    assert r.status_code == 422
    assert "v1.38" in r.text


def test_missing_q_422():
    assert client().get("/search", params={"version": "v1.38"}).status_code == 422


def test_bad_mode_422():
    r = client().get("/search", params={"q": "x", "version": "v1.38", "mode": "nope"})
    assert r.status_code == 422


def test_search_ok():
    r = client().get("/search", params={"q": "scale", "version": "v1.37"})
    body = r.json()
    assert r.status_code == 200
    assert body["version"] == "v1.37" and body["mode"] == "hybrid_rerank"
    assert len(body["hits"]) == 5
    assert body["hits"][0]["url"].startswith("https://v1-37.docs.kubernetes.io/docs/")
    assert set(body["hits"][0]) >= {"url", "heading_path", "anchor", "text", "score", "page_path"}
    assert body["took_ms"] >= 0


def test_query_too_long_422():
    r = client().get("/search", params={"q": "x" * 2001, "version": "v1.38"})
    assert r.status_code == 422


# ---------- POST /ask ----------


def fake_ask(question, version):
    return {
        "status": "answered",
        "version": version,
        "answer": f"A for {question} [1].",
        "citations": [],
        "closest_sections": [],
        "attempts": 1,
        "check": {"passed": True, "problems": []},
        "usage": {"calls": 2, "prompt_tokens": 1, "completion_tokens": 1, "cached": False},
        "models": {"writer": "w", "checker": "c"},
        "llm": "fake",
        "took_ms": 1.0,
    }


def ask_client(fn=fake_ask):
    return TestClient(create_app(search_fn=fake_search, answer_fn=fn, load_models=False))


def test_ask_ok():
    r = ask_client().post("/ask", json={"question": "How to scale?", "version": "v1.37"})
    assert r.status_code == 200
    assert r.json()["status"] == "answered" and r.json()["version"] == "v1.37"


def test_ask_unknown_version_422():
    r = ask_client().post("/ask", json={"question": "x", "version": "v9"})
    assert r.status_code == 422 and "v1.38" in r.text


def test_ask_question_validation():
    c = ask_client()
    assert c.post("/ask", json={"question": "", "version": "v1.38"}).status_code == 422
    assert c.post("/ask", json={"question": "   ", "version": "v1.38"}).status_code == 422
    assert c.post("/ask", json={"question": "x" * 501, "version": "v1.38"}).status_code == 422
    assert c.post("/ask", json={"version": "v1.38"}).status_code == 422


def test_ask_internal_error_is_error_status_without_details():
    def boom(q, v):
        raise RuntimeError("secret internals")

    r = ask_client(boom).post("/ask", json={"question": "x", "version": "v1.38"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "error" and body["answer"] is None
    assert "secret internals" not in r.text


def test_ask_end_to_end_with_fake_llm():
    from gatekube.answer.graph import Answerer
    from gatekube.llm.fake import FakeLLMClient
    from gatekube.settings import Settings

    s = Settings(_env_file=None)

    def search4(q, v, n, cand):
        return [
            Hit(
                sec(v, anchor="scale", text="S > Scaling\n\nUse kubectl scale to scale."),
                1.0,
                "rerank",
            )
        ]

    ans = Answerer(s, FakeLLMClient(), search4)
    c = ask_client(lambda q, v: ans.ask(q, v, purpose="demo"))
    body = c.post("/ask", json={"question": "How do I scale?", "version": "v1.36"}).json()
    assert body["status"] == "answered" and body["llm"] == "fake"
    assert body["citations"][0]["url"].startswith("https://v1-36.docs.kubernetes.io/")


def test_concurrency_is_capped_and_requests_queue(monkeypatch):
    """At most `max_concurrent_requests` searches run at once; the rest wait (no errors)."""
    import threading
    import time as _t
    from concurrent.futures import ThreadPoolExecutor

    from gatekube.settings import get_settings

    monkeypatch.setattr(get_settings(), "max_concurrent_requests", 2)
    lock, running, peak = threading.Lock(), [0], [0]

    def slow_search(query, version, mode):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        _t.sleep(0.05)
        with lock:
            running[0] -= 1
        return fake_search(query, version, mode)

    c = TestClient(create_app(search_fn=slow_search, load_models=False))
    with ThreadPoolExecutor(8) as ex:
        codes = list(
            ex.map(
                lambda i: c.get("/search", params={"q": f"x{i}", "version": "v1.38"}).status_code,
                range(16),
            )
        )
    assert codes == [200] * 16
    assert peak[0] <= 2


def test_busy_returns_503_after_queue_timeout(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from gatekube.settings import get_settings

    monkeypatch.setattr(get_settings(), "max_concurrent_requests", 1)
    monkeypatch.setattr(get_settings(), "queue_timeout_s", 0.05)
    release = threading.Event()

    def blocking(query, version, mode):
        release.wait(2)
        return fake_search(query, version, mode)

    c = TestClient(create_app(search_fn=blocking, load_models=False))
    with ThreadPoolExecutor(2) as ex:
        first = ex.submit(c.get, "/search", params={"q": "a", "version": "v1.38"})
        import time as _t

        _t.sleep(0.02)
        second = c.get("/search", params={"q": "b", "version": "v1.38"})
        release.set()
        assert first.result().status_code == 200
    assert second.status_code == 503
    assert "busy" in second.text


def test_database_down_gives_503_not_500():
    import psycopg

    def down(query, version, mode):
        raise psycopg.OperationalError("connection refused")

    c = TestClient(create_app(search_fn=down, load_models=False))
    r = c.get("/search", params={"q": "x", "version": "v1.38"})
    assert r.status_code == 503
    assert "database unavailable" in r.text
    assert c.get("/healthz").status_code == 200  # liveness stays up


def test_readyz_reflects_database():
    import psycopg

    def ok():
        return None

    def bad():
        raise psycopg.OperationalError("down")

    assert (
        TestClient(create_app(search_fn=fake_search, load_models=False, ready_fn=ok))
        .get("/readyz")
        .status_code
        == 200
    )
    r = TestClient(create_app(search_fn=fake_search, load_models=False, ready_fn=bad)).get(
        "/readyz"
    )
    assert r.status_code == 503


def test_missing_recordings_only_disables_ask(tmp_path):
    """LLM_MODE=recorded with no recordings file: the API starts; /ask says why it can't."""
    import pytest

    from gatekube.api import _make_ask_fn
    from gatekube.settings import get_settings

    s = get_settings().model_copy(
        update={"llm_mode": "recorded", "llm_record_path": str(tmp_path / "none.jsonl")}
    )
    ask = _make_ask_fn(s, conn=None, pool_search=lambda *a: [])
    with pytest.raises(RuntimeError, match="recordings"):
        ask("what is a pod", "v1.38")


def test_index_not_built_gives_503():
    import psycopg

    def no_tables(query, version, mode):
        raise psycopg.errors.UndefinedTable('relation "section_refs" does not exist')

    r = TestClient(create_app(search_fn=no_tables, load_models=False)).get(
        "/search", params={"q": "x", "version": "v1.38"}
    )
    assert r.status_code == 503
    assert "index not built" in r.text


def test_ask_body_too_large_is_413():
    """Security review SEC-03: oversized bodies are refused before parsing."""
    c = TestClient(
        create_app(
            search_fn=fake_search, load_models=False, answer_fn=lambda q, v: {"status": "answered"}
        )
    )
    r = c.post(
        "/ask",
        content=b'{"question":"' + b"a" * 200_000 + b'","version":"v1.38"}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413


def test_nul_byte_in_query_is_422():
    """Security review SEC-09: a NUL byte made Postgres raise -> 500."""
    c = TestClient(create_app(search_fn=fake_search, load_models=False))
    assert c.get("/search", params={"q": "pod\x00", "version": "v1.38"}).status_code == 422
    r = c.post("/ask", json={"question": "pod\x00", "version": "v1.38"})
    assert r.status_code == 422


def test_ask_rate_limited_per_client(monkeypatch):
    """Security review SEC-01: one client can't spend the whole daily Groq demo budget."""
    from gatekube.settings import get_settings

    monkeypatch.setattr(get_settings(), "ask_per_client_per_minute", 2)
    c = TestClient(
        create_app(
            search_fn=fake_search, load_models=False, answer_fn=lambda q, v: {"status": "answered"}
        )
    )
    codes = [
        c.post("/ask", json={"question": "q", "version": "v1.38"}).status_code for _ in range(3)
    ]
    assert codes == [200, 200, 429]


def test_health_answers_while_all_work_slots_are_busy(monkeypatch):
    """Security review SEC-02: liveness must not queue behind slow /ask requests."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from gatekube.settings import get_settings

    monkeypatch.setattr(get_settings(), "max_concurrent_requests", 1)
    release = threading.Event()

    def slow(q, v, m):
        release.wait(3)
        return []

    c = TestClient(create_app(search_fn=slow, load_models=False, ready_fn=lambda: None))
    with ThreadPoolExecutor(1) as ex:
        busy = ex.submit(c.get, "/search", params={"q": "a", "version": "v1.38"})
        import time as _t

        _t.sleep(0.1)
        t0 = _t.perf_counter()
        assert c.get("/healthz").status_code == 200
        assert c.get("/readyz").status_code == 200
        assert _t.perf_counter() - t0 < 1.0
        release.set()
        busy.result()


def test_docs_hidden_by_default():
    """Security review SEC-07: no public /docs or /openapi.json unless enabled."""
    c = TestClient(create_app(search_fn=fake_search, load_models=False))
    assert c.get("/docs").status_code == 404
    assert c.get("/openapi.json").status_code == 404
