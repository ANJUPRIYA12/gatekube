import json

import pytest

from gatekube.llm.fake import FakeLLMClient
from gatekube.llm.recorded import RecordedLLMClient, RecordingClient
from gatekube.llm.types import LLMRequest, RecordingMissing


def req(u="hello"):
    return LLMRequest.chat("m", "sys", u, max_tokens=50)


def test_record_then_replay(tmp_path):
    path = tmp_path / "rec" / "replies.jsonl"
    rec = RecordingClient(FakeLLMClient(), path)
    live = rec.complete(req("scale statefulset"))
    rec.complete(req("other"))
    lines = path.read_text().splitlines()
    assert len(lines) == 2
    row = json.loads(lines[0])
    assert row["key"] == req("scale statefulset").cache_key()
    assert row["source"] == "fake" and "messages" not in row  # replies only, no prompts

    replay = RecordedLLMClient(path)
    got = replay.complete(req("scale statefulset"))
    assert got.text == live.text and got.source == "recorded"
    assert got.prompt_tokens == live.prompt_tokens


def test_replay_missing_raises(tmp_path):
    p = tmp_path / "r.jsonl"
    p.write_text("")
    with pytest.raises(RecordingMissing):
        RecordedLLMClient(p).complete(req())


def test_replay_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        RecordedLLMClient(tmp_path / "none.jsonl")
