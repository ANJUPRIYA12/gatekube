import pytest

from gatekube.search.retrieve import MODES, UnknownVersion, search
from gatekube.settings import Settings
from tests.fakes import FakeEmbedder, FakeReranker
from tests.helpers import sec

pytestmark = pytest.mark.integration

S = Settings(_env_file=None)
E, R = FakeEmbedder(), FakeReranker()


@pytest.fixture
def seeded(store):
    store.sync_version(
        "v1.38",
        [
            sec(
                "v1.38",
                "concepts/deploy.md",
                "scaling",
                "Deployments > Scaling\n\nScale a "
                "Deployment with kubectl scale deployment --replicas",
            ),
            sec("v1.38", "concepts/secret.md", "intro", "Secrets\n\nSecrets hold passwords"),
        ]
        + [
            sec("v1.38", f"concepts/p{i}.md", "x", f"Filler page {i} about nodes") for i in range(8)
        ],
    )
    store.sync_version(
        "v1.36",
        [
            sec(
                "v1.36",
                "concepts/old.md",
                "legacy",
                "OnlyInOld\n\nzebrafeature scale Deployment replicas legacy",
            ),
        ],
    )
    missing = store.hashes_missing_embeddings()
    store.set_embeddings(
        [(h, v) for (h, _), v in zip(missing, E.embed_docs([t for _, t in missing]), strict=True)]
    )
    return store


@pytest.mark.parametrize("mode", MODES)
def test_finds_relevant(seeded, mode):
    hits = search(seeded, E, R, "how to scale a deployment replicas", "v1.38", mode, S)
    assert hits[0].section.anchor == "scaling"


@pytest.mark.parametrize("mode", MODES)
def test_version_filter_never_leaks(seeded, mode):
    hits = search(seeded, E, R, "zebrafeature legacy scale deployment", "v1.38", mode, S)
    assert all(h.section.version == "v1.38" for h in hits)
    assert "legacy" not in {h.section.anchor for h in hits}
    hits36 = search(seeded, E, R, "zebrafeature legacy", "v1.36", mode, S)
    assert hits36 and hits36[0].section.anchor == "legacy"


def test_unknown_version_raises(seeded):
    with pytest.raises(UnknownVersion):
        search(seeded, E, R, "x", "v1.99", "hybrid", S)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    "q",
    [
        "",
        "!!!",
        "kubectl get pods -o jsonpath='{.items[*]}'",
        "a & b | !c:",
        '"unclosed',
        "   ",
        "<script>",
        "x" * 3000,
    ],
)
def test_awkward_queries_do_not_crash(seeded, mode, q):
    hits = search(seeded, E, R, q, "v1.38", mode, S)
    assert isinstance(hits, list) and len(hits) <= 5


@pytest.mark.parametrize("mode", MODES)
def test_returns_at_most_five(seeded, mode):
    assert len(search(seeded, E, R, "nodes filler page", "v1.38", mode, S)) <= 5


def test_parts_collapse_to_one_hit(store):
    store.sync_version(
        "v1.38",
        [
            sec("v1.38", "concepts/a.md", "big", "Big\n\nalpha beta gamma", part=0),
            sec("v1.38", "concepts/a.md", "big", "Big\n\nalpha beta delta", part=1),
        ],
    )
    missing = store.hashes_missing_embeddings()
    store.set_embeddings([(h, E.embed_query(t)) for h, t in missing])
    hits = search(store, E, R, "alpha beta", "v1.38", "hybrid_rerank", S)
    assert len({(h.section.page_path, h.section.anchor) for h in hits}) == len(hits)


def test_keyword_matches_when_not_all_words_present(seeded):
    """Regression: natural questions contain words no section has; keyword search must still
    match on the words that do appear (OR semantics), ranking sections with more of them first."""
    from gatekube.search.retrieve import keyword

    hits = keyword(
        seeded, "My team wonders how we could scale our Deployment replicas quickly?", "v1.38", 5
    )
    assert hits and hits[0].section.anchor == "scaling"


def test_keyword_handles_lexemes_with_quotes_and_symbols(seeded):
    from gatekube.search.retrieve import keyword

    for q in ["it's", "o'brien's pod", "a:b|c&d", "/usr/bin/kubelet", "k8s.io/api"]:
        assert isinstance(keyword(seeded, q, "v1.38", 5), list)


@pytest.mark.parametrize("mode", MODES)
def test_parallel_searches_on_one_store(seeded, mode):
    """Regression: the API serves requests from a thread pool with ONE Store; a single shared
    psycopg connection broke under parallel requests (500s in the 512 MB bench)."""
    from concurrent.futures import ThreadPoolExecutor

    def one(i):
        return search(seeded, E, R, f"scale deployment replicas {i}", "v1.38", mode, S)

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(one, range(40)))
    assert all(r and r[0].section.anchor == "scaling" for r in results)
