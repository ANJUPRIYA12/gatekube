import json

from gatekube.answer.citations import deterministic_check, split_statements
from gatekube.answer.prompts import build_checker_request, build_writer_request, parse_checker
from gatekube.llm.fake import FakeLLMClient
from gatekube.settings import Settings
from tests.helpers import sec

S = Settings(_env_file=None)
SECS = [
    sec(
        "v1.37",
        anchor="scale",
        text="StatefulSets > Scaling\n\nUse kubectl scale statefulsets "
        "web --replicas=5 to scale a StatefulSet. Scaling happens in order.",
    ),
    sec("v1.37", anchor="other", text="Pods > Intro\n\nPods are the smallest deployable units."),
]


def test_writer_answers_from_relevant_section_with_citations():
    fake = FakeLLMClient()
    r = fake.complete(build_writer_request(S, "How do I scale a StatefulSet?", "v1.37", SECS))
    assert r.source == "fake" and r.prompt_tokens > 0 and r.completion_tokens > 0
    assert r.text.startswith("In Kubernetes v1.37,")
    st = split_statements(r.text)
    assert st and deterministic_check(st, SECS, "v1.37") == []
    assert 1 in st[0].cites


def test_writer_refuses_irrelevant_or_empty():
    fake = FakeLLMClient()
    r = fake.complete(build_writer_request(S, "What is the airspeed of a swallow?", "v1.37", SECS))
    assert r.text == "INSUFFICIENT"
    r = fake.complete(build_writer_request(S, "How do I scale?", "v1.37", []))
    assert r.text == "INSUFFICIENT"


def test_deterministic():
    a = FakeLLMClient().complete(build_writer_request(S, "scale statefulset", "v1.37", SECS))
    b = FakeLLMClient().complete(build_writer_request(S, "scale statefulset", "v1.37", SECS))
    assert a == b


def test_checker_structural_judgement():
    st = split_statements("You scale with kubectl scale statefulsets [1]. Bananas are yellow [2].")
    r = FakeLLMClient().complete(build_checker_request(S, "v1.37", st, SECS))
    verdict = parse_checker(r.text, 2)
    assert verdict[0]["supported"] is True and verdict[1]["supported"] is False
    json.loads(r.text)
