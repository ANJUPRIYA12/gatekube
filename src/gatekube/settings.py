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

    @field_validator("groq_api_key", mode="before")
    @classmethod
    def _empty_key_is_none(cls, v):
        return None if v in ("", None) else v


@lru_cache
def get_settings() -> Settings:
    return Settings()
