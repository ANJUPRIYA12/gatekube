import math

import pytest

pytestmark = pytest.mark.models


@pytest.fixture(scope="module")
def embedder():
    from gatekube.models.encoders import FastEmbedEmbedder

    return FastEmbedEmbedder("BAAI/bge-small-en-v1.5")


@pytest.fixture(scope="module")
def reranker():
    from gatekube.models.encoders import FastEmbedReranker

    return FastEmbedReranker("Xenova/ms-marco-MiniLM-L-6-v2")


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_query_vector_shape(embedder):
    v = embedder.embed_query("How do I scale a Deployment?")
    assert len(v) == 384 == embedder.dim
    assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-3)


def test_meaning_closer(embedder):
    q = embedder.embed_query("How do I scale a Deployment?")
    scale, secret = embedder.embed_docs(
        [
            "Use kubectl scale to change the number of replicas of a Deployment.",
            "A Secret holds a small amount of sensitive data such as a password.",
        ]
    )
    assert _cos(q, scale) > _cos(q, secret)


def test_reranker_orders(reranker):
    s = reranker.score(
        "how to scale a deployment",
        [
            "Secrets store passwords.",
            "Run kubectl scale deployment/web --replicas=5 to scale a Deployment.",
            "Nodes are machines.",
        ],
    )
    assert s.index(max(s)) == 1
