"""Small CPU models: a text embedder and a cross-encoder reranker (ONNX via fastembed)."""

from __future__ import annotations

import os
from typing import Protocol

# Hugging Face's "xet" transfer needs extra hosts; plain HTTPS download is enough for us.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")


class Embedder(Protocol):
    dim: int

    def embed_docs(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(self, model_name: str, threads: int | None = None, batch_size: int = 32,
                 cache_dir: str | None = None):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(model_name=model_name, threads=threads, cache_dir=cache_dir)
        self.batch_size = batch_size
        self.dim = len(next(iter(self.model.query_embed(["x"]))))

    def embed_docs(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self.model.passage_embed(texts, batch_size=self.batch_size)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self.model.query_embed([text]))).tolist()


class FastEmbedReranker:
    def __init__(self, model_name: str, threads: int | None = None, cache_dir: str | None = None):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.model = TextCrossEncoder(model_name=model_name, threads=threads,
                                      cache_dir=cache_dir)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(x) for x in self.model.rerank(query, texts)]
