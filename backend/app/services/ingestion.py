"""Ingestion pipeline: text -> chunks -> tier classification -> embeddings -> Qdrant.

`run_indexing_job` is the background entrypoint (FastAPI BackgroundTasks):
it owns its own DB session, flips Document.status indexing -> indexed/failed,
and never raises into the request cycle.
"""
from __future__ import annotations

import logging
import uuid
from collections import Counter
from datetime import date

from langchain_text_splitters import RecursiveCharacterTextSplitter
from qdrant_client.models import FieldCondition, Filter, MatchValue, PointStruct

from app.core.config import settings
from app.services import vector_store as vs
from app.services.memory_weighting import classify_tier

logger = logging.getLogger("aegis.ingestion")

_UPSERT_BATCH = 256

_splitter = RecursiveCharacterTextSplitter(
    chunk_size=settings.CHUNK_SIZE,
    chunk_overlap=settings.CHUNK_OVERLAP,
    separators=["\n\n", "\n", ". ", " ", ""],
)


def ingest_text(
    *,
    persona_id: uuid.UUID,
    document_id: uuid.UUID,
    text: str,
    title: str,
    source_type: str,
    memory_tier: str,
    authored_on: date | None,
) -> tuple[int, dict[str, int]]:
    """Chunk, classify, embed, and upsert one document.

    Returns (chunks_indexed, tier_breakdown). Chunks are classified
    individually when tier == "auto" — a single journal entry often mixes
    a core belief with three paragraphs of daily noise, and per-chunk
    tiers are what let memory weighting separate them later.
    """
    chunks = [c.strip() for c in _splitter.split_text(text) if c.strip()]
    if not chunks:
        return 0, {}

    tiers = [
        classify_tier(chunk) if memory_tier == "auto" else memory_tier
        for chunk in chunks
    ]

    vectors = vs.get_embedder().embed_documents(chunks)

    points = [
        PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload={
                "persona_id": str(persona_id),
                "document_id": str(document_id),
                "title": title,
                "text": chunk,
                "memory_tier": tier,
                "source_type": source_type,
                "authored_on": authored_on.isoformat() if authored_on else None,
                "chunk_index": i,
            },
        )
        for i, (chunk, tier, vector) in enumerate(zip(chunks, tiers, vectors))
    ]

    client = vs.get_qdrant()
    for start in range(0, len(points), _UPSERT_BATCH):
        client.upsert(
            collection_name=settings.QDRANT_COLLECTION,
            points=points[start : start + _UPSERT_BATCH],
            wait=True,
        )
    return len(points), dict(Counter(tiers))


def run_indexing_job(
    document_id: str,
    persona_id: str,
    text: str,
    title: str,
    source_type: str,
    memory_tier: str,
    authored_on_iso: str | None,
) -> None:
    """Background task body. Primitive args only (no detached ORM objects)."""
    from app.db import session as db_session  # late import: test-patchable
    from app.models.document import Document

    db = db_session.SessionLocal()
    try:
        doc = db.get(Document, uuid.UUID(document_id))
        if doc is None:
            logger.error("indexing job: document %s vanished", document_id)
            return
        try:
            count, breakdown = ingest_text(
                persona_id=uuid.UUID(persona_id),
                document_id=uuid.UUID(document_id),
                text=text,
                title=title,
                source_type=source_type,
                memory_tier=memory_tier,
                authored_on=date.fromisoformat(authored_on_iso) if authored_on_iso else None,
            )
            doc.chunk_count = count
            doc.status = "indexed"
            logger.info(
                "indexed document %s: %d chunks %s", document_id, count, breakdown
            )
        except Exception:
            logger.exception("indexing failed for document %s", document_id)
            doc.status = "failed"
            # ingest_text upserts in batches, so a failure partway through
            # leaves earlier batches live in Qdrant. Those vectors carry this
            # persona_id and WOULD be retrieved — the persona would speak from
            # a fragment of a document the system considers failed. Roll them
            # back so `failed` means "nothing of this document is retrievable".
            try:
                delete_document_vectors(uuid.UUID(document_id))
            except Exception:
                logger.exception(
                    "rollback of partial vectors failed for document %s; "
                    "document is marked failed but may have orphaned chunks",
                    document_id,
                )
                doc.status = "failed_dirty"
        db.commit()
    finally:
        db.close()


def delete_document_vectors(document_id: uuid.UUID) -> None:
    vs.get_qdrant().delete(
        collection_name=settings.QDRANT_COLLECTION,
        points_selector=Filter(
            must=[
                FieldCondition(
                    key="document_id", match=MatchValue(value=str(document_id))
                )
            ]
        ),
        wait=True,
    )
