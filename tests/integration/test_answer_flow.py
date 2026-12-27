"""Full answer flow on a real (throwaway) Postgres schema with fake encoders and fake LLM."""

import pytest

from gatekube.answer.graph import Answerer
from gatekube.llm.client import ManagedClient
from gatekube.llm.fake import FakeLLMClient
from gatekube.llm.ledger import PgBudgetLedger, PgReplyCache, migrate_llm
from gatekube.search.retrieve import search
from gatekube.settings import Settings
from tests.fakes import FakeEmbedder, FakeReranker
from tests.helpers import sec

pytestmark = pytest.mark.integration
S = Settings(_env_file=None)
E, R = FakeEmbedder(), FakeReranker()


@pytest.fixture
def answerer(store):
    for v in ("v1.37", "v1.36"):
        store.sync_version(
            v,
            [
                sec(
                    v,
                    "tasks/scale.md",
                    "scaling",
                    "StatefulSets > Scaling\n\nUse kubectl scale "
                    f"statefulsets web --replicas=5 to scale a StatefulSet in {v}.",
                ),
                sec(v, "concepts/secret.md", "intro", "Secrets\n\nSecrets hold passwords."),
            ],
        )
    missing = store.hashes_missing_embeddings()
    store.set_embeddings(
        [(h, v) for (h, _), v in zip(missing, E.embed_docs([t for _, t in missing]), strict=True)]
    )
    migrate_llm(store.conn)
    llm = ManagedClient(
        FakeLLMClient(),
        PgBudgetLedger(store.conn, {"demo": 3, "tests": 3}),
        PgReplyCache(store.conn),
    )

    def pool(q, v, n, cand):
        wide = S.model_copy(update={"keyword_k": cand, "vector_k": cand, "rerank_candidates": cand})
        return search(store, E, R, q, v, "hybrid_rerank", wide, top_n=n)

    return Answerer(S, llm, pool), store


def test_answer_cites_requested_version_only(answerer):
    a, _ = answerer
    out = a.ask("How do I scale a StatefulSet?", "v1.36", purpose="tests")
    assert out["status"] == "answered"
    assert all(c["url"].startswith("https://v1-36.") for c in out["citations"])
    assert "v1.36" in out["answer"]


def test_budget_persists_and_cache_reuses(answerer):
    a, store = answerer
    a.ask("How do I scale a StatefulSet?", "v1.37", purpose="tests")  # 2 calls
    again = a.ask("How do I scale a StatefulSet?", "v1.37", purpose="tests")
    assert again["usage"]["cached"] is True
    with store.conn.cursor() as cur:
        cur.execute("SELECT model, used FROM llm_budget WHERE purpose = 'tests' ORDER BY model")
        assert sorted(cur.fetchall()) == sorted([(S.checker_model, 1), (S.writer_model, 1)])


def test_budget_exhausted_shows_sections(answerer):
    a, _ = answerer
    qs = [
        "How do I scale a StatefulSet?",
        "scale statefulsets replicas web",
        "kubectl scale statefulsets",
        "statefulset scale replicas 5",
    ]
    outs = [a.ask(q, "v1.37", purpose="demo") for q in qs]
    assert outs[-1]["status"] == "budget_exhausted"
    assert outs[-1]["answer"] is None and outs[-1]["closest_sections"]
