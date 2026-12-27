# 0005 — Small CPU models via fastembed (ONNX)

**Status:** accepted, 2026-12-26

## Context
Search must run on CPU inside 512 MB (Render free size), with no paid APIs.

## Decision
- Embedder: `BAAI/bge-small-en-v1.5` (384 dims; fastembed serves a quantized ONNX copy,
  `Qdrant/bge-small-en-v1.5-onnx-Q`, ~65 MB on disk).
- Reranker: `Xenova/ms-marco-MiniLM-L-6-v2` cross-encoder (~88 MB on disk incl. tokenizer).
- Runtime: fastembed 0.10 (ONNX Runtime), not PyTorch — far smaller memory and image.
- Both names are settings (`EMBED_MODEL`, `RERANK_MODEL`), confirmed in fastembed's supported
  model lists on 2026-12-26.
- `HF_HUB_DISABLE_XET=1`: Hugging Face's newer "xet" transfer needs extra hosts; plain HTTPS
  download is enough.

## Alternatives
- sentence-transformers + PyTorch: same models, but PyTorch alone is several hundred MB.
- bge-base / bge-reranker-base: likely better quality, ~3–4× the memory and latency.
- Hosted embeddings API: violates zero cost / CPU-only.

## Consequences
- The embedder reads ≤512 tokens, so sections are windowed at 350 words (decision 0003).
- Full index of 5,220 distinct texts embedded in 213 s on 4 CPUs (measured 2026-12-26).
