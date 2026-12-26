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
