"""Build the configured models once per process."""

from functools import lru_cache

from gatekube.models.encoders import FastEmbedEmbedder, FastEmbedReranker
from gatekube.settings import get_settings


@lru_cache
def get_embedder() -> FastEmbedEmbedder:
    s = get_settings()
    return FastEmbedEmbedder(s.embed_model, threads=s.model_threads, cache_dir=s.model_cache_dir)


@lru_cache
def get_reranker() -> FastEmbedReranker:
    s = get_settings()
    return FastEmbedReranker(s.rerank_model, threads=s.model_threads, cache_dir=s.model_cache_dir)
