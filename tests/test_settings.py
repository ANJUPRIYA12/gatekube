from gatekube.settings import Settings


def test_defaults_match_brief(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    s = Settings(_env_file=None)
    assert s.top_n == 5
    assert s.versions == ("v1.38", "v1.37", "v1.36")
    assert s.writer_model == "openai/gpt-oss-120b"
    assert s.checker_model == "openai/gpt-oss-20b"
    assert s.backup_writer_model == "qwen/qwen3.8-27b"
    assert s.llm_daily_budget_demo + s.llm_daily_budget_tests == 100


def test_groq_key_never_in_repr(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "sk-test-123")
    s = Settings(_env_file=None)
    assert "sk-test-123" not in repr(s)
    assert "sk-test-123" not in str(s)
    assert "sk-test-123" not in s.model_dump_json()
    assert s.groq_api_key.get_secret_value() == "sk-test-123"


def test_missing_groq_key_is_none(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert Settings(_env_file=None).groq_api_key is None


def test_empty_groq_key_is_none(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    assert Settings(_env_file=None).groq_api_key is None
