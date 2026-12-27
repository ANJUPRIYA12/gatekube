"""All tunables and model names live here, read from the environment / .env."""

from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://gatekube:gatekube@localhost:5432/gatekube"

    # Search
    versions: tuple[str, ...] = ("v1.38", "v1.37", "v1.36")
    embed_model: str = "BAAI/bge-small-en-v1.5"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    embed_dim: int = 384
    keyword_k: int = 20
    vector_k: int = 20
    rrf_k: int = 60
    rerank_candidates: int = 20
    top_n: int = 5
    # API: requests doing search/LLM work at once; the rest wait up to queue_timeout_s, then 503.
    # Small on purpose: CPU models in 512 MB gain nothing from more parallelism.
    max_concurrent_requests: int = 4
    queue_timeout_s: float = 30.0
    # Abuse limits (security review): per-client /ask calls per minute (0 = off), max request
    # body, and whether to expose FastAPI's /docs and /openapi.json.
    ask_per_client_per_minute: int = 5
    max_body_bytes: int = 16_384
    expose_api_docs: bool = False
    # Trusted proxies in front of the API that append to X-Forwarded-For (0 = use the socket
    # address). Set to the real number of hops in a deployment; too high lets clients forge it.
    forwarded_hops: int = 0
    model_cache_dir: str = ".cache/models"
    model_threads: int | None = None
    data_dir: str = "data/raw"
    sources_file: str = "config/sources.yaml"

    # LLM (Groq free tier). Key is optional: without it the fake client is used.
    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    writer_model: str = "openai/gpt-oss-120b"
    checker_model: str = "openai/gpt-oss-20b"
    backup_writer_model: str = "qwen/qwen3.8-27b"
    llm_daily_budget_demo: int = 40
    llm_daily_budget_tests: int = 60
    llm_requests_per_minute: int = 10
    llm_tokens_per_minute: int = 8000
    llm_target_tokens_per_call: int = 2000
    llm_cache_dir: str = "llm_cache"
    # The limits above are from the brief (Groq free tier, 26 Dec 2026). console.groq.com was
    # not reachable from the build machine, so they are UNVERIFIED; reply headers
    # (x-ratelimit-*) override the limiter's view at run time.
    llm_tokens_per_day: int = 200_000
    # "auto": Groq if GROQ_API_KEY is set, else fake. "fake" | "recorded" | "groq" force a client.
    llm_mode: str = "auto"
    llm_record_path: str = "eval/recordings/replies.jsonl"
    llm_record: bool = False  # wrap the real client and append every reply to llm_record_path
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 3  # 429 / 5xx retries per call, then RateLimited / LLMUnavailable
    llm_max_wait_s: float = 90.0  # longest the queue or a retry-after may make a call wait
    # Completion caps; prompt budget = llm_target_tokens_per_call - max_tokens.
    writer_max_tokens: int = 700
    checker_max_tokens: int = 500
    # gpt-oss models take reasoning_effort low|medium|high (Groq reasoning docs; unverified
    # here, see docs/decisions/0012). Low keeps hidden reasoning tokens small.
    writer_reasoning_effort: str | None = "low"
    checker_reasoning_effort: str | None = "low"
    backup_reasoning_effort: str | None = "none"
    writer_temperature: float = 0.0
    checker_temperature: float = 0.0

    # Optional Langfuse tracing: on only when all three are set (and the extra is installed)
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str | None = None

    # Answering
    writer_prompt_path: str = "prompts/writer.md"
    checker_prompt_path: str = "prompts/checker.md"
    widen_top_n: int = 8
    widen_candidates: int = 40
    max_question_chars: int = 500

    # Index subset (CI / kind): empty = everything in sources.yaml
    index_versions: tuple[str, ...] = ()
    index_page_globs: tuple[str, ...] = ()  # fnmatch on page_path, e.g. "concepts/workloads/*"

    # Kafka page updates (phase 4)
    kafka_bootstrap: str = "localhost:9092"
    kafka_topic_updates: str = "gatekube.page-updates"
    kafka_topic_dlq: str = "gatekube.page-updates.dlq"
    kafka_group: str = "gatekube-consumer"
    kafka_partitions: int = 3
    update_max_attempts: int = 3
    update_backoff_seconds: float = 2.0
    update_page_source: str = "git"  # git (local checkout) | http (raw.githubusercontent.com)
    raw_base_url: str = "https://raw.githubusercontent.com/kubernetes/website"
    metrics_port: int = 9100  # /metrics for non-HTTP workers

    # Fault injection for canary/rollback demos only: fraction of requests answered with 500.
    fault_error_rate: float = 0.0

    @field_validator(
        "groq_api_key", "langfuse_secret_key", "langfuse_public_key", "langfuse_host", mode="before"
    )
    @classmethod
    def _empty_key_is_none(cls, v):
        return None if v in ("", None) else v


@lru_cache
def get_settings() -> Settings:
    return Settings()
