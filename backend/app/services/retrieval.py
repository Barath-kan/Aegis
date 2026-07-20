"""Persona-scoped retrieval with memory weighting.

NOTE: this function is synchronous and CPU/IO-bound (ONNX embedding + Qdrant
HTTP). Callers on the event loop MUST dispatch it via run_in_threadpool —
endpoints/chat.py does exactly that.
"""
from __future__ import annotations

import uuid
from typing import Any

from qdrant_client.models import FieldCondition, Filter, MatchValue

from app.core.config import settings
from app.services import vector_store as vs
from app.services.memory_weighting import rescore


def retrieve_memories(persona_id: uuid.UUID, query: str) -> list[dict[str, Any]]:
    """Over-fetch by cosine similarity within one persona, then re-rank
    by tier weight and recency. Returns the weighted top_k hit dicts."""
    query_vector = vs.get_embedder().embed_query(query)

    response = vs.get_qdrant().query_points(
        collection_name=settings.QDRANT_COLLECTION,
        query=query_vector,
        limit=settings.RETRIEVAL_FETCH_K,
        query_filter=Filter(
            must=[
                FieldCondition(
                    key="persona_id", match=MatchValue(value=str(persona_id))
                )
            ]
        ),
        with_payload=True,
    )

    hits = [
        {
            "text": p.payload.get("text", ""),
            "memory_tier": p.payload.get("memory_tier", "daily"),
            "source_type": p.payload.get("source_type", "other"),
            "authored_on": p.payload.get("authored_on"),
            "title": p.payload.get("title", ""),
            "semantic_score": float(p.score),
        }
        for p in response.points
    ]

    return rescore(
        hits,
        top_k=settings.RETRIEVAL_TOP_K,
        half_life_years=settings.RECENCY_HALF_LIFE_YEARS,
    )
