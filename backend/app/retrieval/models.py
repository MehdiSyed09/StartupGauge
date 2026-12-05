"""Local ONNX models (no internet needed after the first download, no API errors).

- Embedder: multilingual-e5-small (int8) turns text into a 384-number vector that captures meaning.
  It understands about 100 languages, so an Urdu question finds English law text.
- Reranker: a cross-encoder that reads (question, passage) together and scores how well the
  passage answers the question. Its score is absolute, unlike cosine similarity, which is
  why it is used for the "is this answer really in the documents?" decision.
"""
from __future__ import annotations

import threading
from functools import lru_cache

import numpy as np

from ..config import settings

_lock = threading.Lock()
_embedder = None
_reranker = None

# e5 models are trained with these prefixes: "query: " for questions, "passage: " for documents
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
_LOCAL_EMBED = "multilingual-e5-small"


def _register_e5():
    """multilingual-e5-small is not in fastembed's built-in list, so we describe it once."""
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType
    if any(m.model == settings.embed_model for m in TextEmbedding._list_supported_models()):
        return
    TextEmbedding.add_custom_model(model=settings.embed_model, pooling=PoolingType.MEAN, normalization=True,
                                   sources=ModelSource(hf="Xenova/multilingual-e5-small"), dim=384,
                                   model_file="onnx/model_quantized.onnx")


def _local(name: str) -> dict:
    """Models shipped inside the project folder (models/local/...) load with no internet.
    If the folder is missing, fastembed downloads the model once into models/."""
    from pathlib import Path
    p = Path(settings.models_dir) / "local" / name
    return {"specific_model_path": str(p)} if p.exists() else {}


def embedder():
    global _embedder
    with _lock:
        if _embedder is None:
            from fastembed import TextEmbedding
            import os
            _register_e5()
            _embedder = TextEmbedding(settings.embed_model, cache_dir=settings.models_dir,
                                      threads=os.cpu_count() or 1, **_local(_LOCAL_EMBED))
    return _embedder


def reranker():
    global _reranker
    with _lock:
        if _reranker is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            import os
            # int8-quantized cross-encoder: 23 MB instead of 91 MB, about 2x faster, same ranking
            _reranker = TextCrossEncoder(settings.rerank_model, cache_dir=settings.models_dir,
                                         threads=os.cpu_count() or 1, **_local("ms-marco-MiniLM-L-6-v2"))
    return _reranker


def embed_passages(texts: list[str], batch_size: int = 16) -> np.ndarray:
    vecs = np.array(list(embedder().embed([PASSAGE_PREFIX + t for t in texts], batch_size=batch_size)),
                    dtype=np.float32)
    return _normalize(vecs)


@lru_cache(maxsize=2048)
def _embed_query_cached(q: str) -> bytes:
    v = np.array(list(embedder().embed([QUERY_PREFIX + q])), dtype=np.float32)
    return _normalize(v)[0].tobytes()


def embed_query(q: str) -> np.ndarray:
    """Cached: asking the same question twice does not re-run the model."""
    return np.frombuffer(_embed_query_cached(q.strip()), dtype=np.float32)


def embed_texts_plain(texts: list[str]) -> np.ndarray:
    """For comparing questions with questions / answers (cache, eval relevancy).
    A single text goes through the same cache as embed_query, so the router and the search never
    embed the same question twice."""
    if len(texts) == 1:
        return embed_query(texts[0])[None, :]
    return _normalize(np.array(list(embedder().embed([QUERY_PREFIX + t for t in texts])), dtype=np.float32))


def rerank_scores(query: str, passages: list[str]) -> list[float]:
    if not passages:
        return []
    return [float(s) for s in reranker().rerank(query, passages, batch_size=32)]


def _normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return v / n
