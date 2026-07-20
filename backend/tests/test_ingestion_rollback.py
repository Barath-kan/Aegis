"""Partial-failure rollback for the ingestion background job.

ingest_text() upserts in batches, so a failure partway through a large
document leaves earlier batches live in Qdrant. Those vectors carry the
persona_id and are therefore retrievable — the persona would answer from a
fragment of a document the system has marked `failed`. That is a
persona-fidelity problem, not just untidy storage, so `failed` must mean
"nothing of this document is retrievable".
"""
import uuid

import pytest

from app.core.config import settings
from app.models.document import Document
from app.models.persona import Persona
from app.models.user import User
from app.services import ingestion, vector_store
from app.services.ingestion import run_indexing_job

# Two upsert batches' worth of chunks (batch size is 256; stride ~680 chars).
_BIG_TEXT = ("I believe in steady work. " * 40 + "\n\n") * 300


class FlakyQdrant:
    """Accepts the first upsert batch, then fails — the exact shape of a
    mid-ingestion network blip or Qdrant restart."""

    def __init__(self):
        self.points: list = []
        self.upserts = 0
        self.deleted_filters: list = []

    def upsert(self, collection_name, points, wait=False):
        self.upserts += 1
        if self.upserts > 1:
            raise RuntimeError("qdrant connection reset mid-ingestion")
        self.points.extend(points)

    def delete(self, collection_name, points_selector, wait=False):
        self.deleted_filters.append(points_selector)
        conds = [(c.key, c.match.value) for c in points_selector.must]
        self.points = [
            p for p in self.points if not all(p.payload.get(k) == v for k, v in conds)
        ]


@pytest.fixture()
def seeded(clean_state):
    """A persona + a Document row in `indexing`, ready for the job to run."""
    from app.db.session import SessionLocal
    from app.core.security import hash_password

    db = SessionLocal()
    user = User(email=f"{uuid.uuid4().hex}@example.com", hashed_password=hash_password("x" * 12))
    db.add(user)
    db.commit()
    persona = Persona(owner_id=user.id, name="Arthur")
    db.add(persona)
    db.commit()
    doc = Document(
        persona_id=persona.id,
        filename="journal.txt",
        source_type="journal",
        memory_tier="auto",
        status="indexing",
    )
    db.add(doc)
    db.commit()
    ids = (str(doc.id), str(persona.id))
    db.close()
    return ids


def test_partial_failure_leaves_no_retrievable_vectors(seeded, monkeypatch):
    doc_id, persona_id = seeded
    flaky = FlakyQdrant()
    monkeypatch.setattr(vector_store, "get_qdrant", lambda: flaky)

    run_indexing_job(doc_id, persona_id, _BIG_TEXT, "journal.txt", "journal", "auto", None)

    # The first batch DID land before the failure...
    assert flaky.upserts >= 2, "test text was too small to span two batches"
    # ...and must have been rolled back, or the persona speaks from a fragment.
    assert flaky.points == [], (
        f"{len(flaky.points)} orphaned vectors remain retrievable for a "
        "document marked failed"
    )
    assert flaky.deleted_filters, "no rollback delete was issued"

    from app.db.session import SessionLocal

    db = SessionLocal()
    doc = db.get(Document, uuid.UUID(doc_id))
    assert doc.status == "failed"
    assert doc.chunk_count == 0
    db.close()


def test_successful_ingestion_still_commits_vectors(seeded, clean_state, monkeypatch):
    """Guard against a rollback that fires on the happy path."""
    doc_id, persona_id = seeded
    run_indexing_job(
        doc_id, persona_id, "I believe in honest work.", "j.txt", "journal", "auto", None
    )
    assert len(clean_state.qdrant.points) > 0

    from app.db.session import SessionLocal

    db = SessionLocal()
    doc = db.get(Document, uuid.UUID(doc_id))
    assert doc.status == "indexed" and doc.chunk_count > 0
    db.close()


def test_rollback_failure_is_flagged_not_swallowed(seeded, monkeypatch):
    """If the rollback itself fails, the document must not claim a clean
    `failed` state — operators need to know orphans may exist."""
    doc_id, persona_id = seeded

    class Unrollbackable(FlakyQdrant):
        def delete(self, *a, **kw):
            raise RuntimeError("qdrant still down")

    monkeypatch.setattr(vector_store, "get_qdrant", lambda: Unrollbackable())
    run_indexing_job(doc_id, persona_id, _BIG_TEXT, "j.txt", "journal", "auto", None)

    from app.db.session import SessionLocal

    db = SessionLocal()
    doc = db.get(Document, uuid.UUID(doc_id))
    assert doc.status == "failed_dirty"
    db.close()
