"""Qdrant client + embedding model singletons.

One collection holds all personas; every point carries a `persona_id` payload
field with a keyword index, and every query filters on it. This scales to
thousands of personas without per-collection overhead, while
`get_owned_persona` in the API layer guarantees callers only ever reach
their own persona_id.

Heavy imports (fastembed/onnxruntime) are deferred into the factory so the
app — and its test suite — can import this module without pulling ONNX.
"""
from __future__ import annotations

from functools import lru_cache

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    PayloadSchemaType,
    ScalarQuantization,
    ScalarQuantizationConfig,
    ScalarType,
    VectorParams,
)

from app.core.config import settings

# Payload fields that MUST be keyword-indexed: persona_id (every query),
# document_id (every delete), memory_tier (analytics/filtered recall).
_INDEXED_FIELDS = ("persona_id", "document_id", "memory_tier")


class Embedder:
    """Thin wrapper over fastembed keeping the LangChain-style interface
    the rest of the codebase calls (embed_documents / embed_query)."""

    def __init__(self, model_name: str) -> None:
        from fastembed import TextEmbedding  # lazy: heavy ONNX import

        self._model = TextEmbedding(model_name=model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vec.tolist() for vec in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


@lru_cache
def get_qdrant() -> QdrantClient:
    return QdrantClient(
        url=settings.QDRANT_URL,
        api_key=settings.QDRANT_API_KEY or None,
        timeout=30,
    )


@lru_cache
def get_embedder() -> Embedder:
    # ONNX, CPU-only, ~130MB — keeps embedding fully local (no data leaves the pod).
    return Embedder(settings.EMBEDDING_MODEL)


def ensure_collection() -> None:
    """Idempotent: creates the collection if missing AND reconciles payload
    indexes on every boot, so upgraded deployments gain new indexes too."""
    client = get_qdrant()

    if not client.collection_exists(settings.QDRANT_COLLECTION):
        client.create_collection(
            collection_name=settings.QDRANT_COLLECTION,
            vectors_config=VectorParams(
                size=settings.EMBEDDING_DIM,
                distance=Distance.COSINE,
                on_disk=True,  # 50-year archives: vectors mmap'd, not RAM-resident
            ),
            quantization_config=ScalarQuantization(
                scalar=ScalarQuantizationConfig(
                    type=ScalarType.INT8, quantile=0.99, always_ram=True
                )
            ),
        )

    existing = set((client.get_collection(settings.QDRANT_COLLECTION).payload_schema or {}).keys())
    for field in _INDEXED_FIELDS:
        if field not in existing:
            client.create_payload_index(
                collection_name=settings.QDRANT_COLLECTION,
                field_name=field,
                field_schema=PayloadSchemaType.KEYWORD,
            )
