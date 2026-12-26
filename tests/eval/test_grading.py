import pytest

from gatekube.eval.answers import fact_in, tokens


def test_tokens_split_flags_and_placeholders():
    assert tokens("kubectl scale --replicas=<n>") == ["kubectl", "scale", "replicas", "<n>"]


@pytest.mark.parametrize(
    "fact,answer,ok",
    [
        (
            "kubectl scale statefulsets <name> --replicas=<n>",
            "Run `kubectl scale statefulsets web --replicas=3` [1].",
            True,
        ),
        (
            "kubectl scale statefulsets <name> --replicas=<n>",
            "Run kubectl scale statefulsets my-web-app --replicas=3 [1].",
            True,
        ),
        ("kubectl scale statefulsets <name> --replicas=<n>", "Use kubectl apply [1].", False),
        (
            "Pods are the smallest deployable units",
            "In v1.38, pods are the smallest deployable units of computing [1].",
            True,
        ),
        ("Pods are the smallest deployable units", "Pods are big [1].", False),
        ("enabled by default", "The feature is Enabled by default [2].", True),
        ("passwords", "Secrets hold passwords [1].", True),
    ],
)
def test_fact_in(fact, answer, ok):
    assert fact_in(fact, answer) is ok


def test_coverage_fallback_accepts_reordered_words():
    # all content words present but not contiguous -> accepted by the 0.8 coverage rule
    assert fact_in("default memory limit 512Mi", "The memory limit by default is 512Mi [1].")
