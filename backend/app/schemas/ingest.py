import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import settings

SourceType = Literal["journal", "voice_transcript", "decision_log", "letter", "other"]
MemoryTier = Literal["core_value", "life_event", "reflection", "daily", "auto"]


class IngestTextRequest(BaseModel):
    """Ingest raw text (journal entry, transcript, etc.) for a persona."""

    text: str = Field(min_length=1, max_length=settings.MAX_TEXT_CHARS)
    title: str = Field(default="untitled", max_length=500)
    source_type: SourceType = "journal"
    # "auto" lets the heuristic classifier assign the tier per chunk.
    memory_tier: MemoryTier = "auto"
    authored_on: date | None = None


class DocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    source_type: str
    memory_tier: str
    authored_on: date | None
    chunk_count: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class IngestAccepted(BaseModel):
    """Returned immediately; indexing continues in the background.
    Poll GET /documents until status is `indexed` (or `failed`)."""

    document: DocumentOut
