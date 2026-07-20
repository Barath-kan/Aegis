import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Document(Base):
    """Ingestion audit record. The chunk vectors themselves live in Qdrant;
    this row lets us list, re-index, or delete a source document."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    persona_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("personas.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(500))
    source_type: Mapped[str] = mapped_column(String(50))  # journal|voice_transcript|decision_log|letter|other
    memory_tier: Mapped[str] = mapped_column(String(30))  # core_value|life_event|reflection|daily|auto
    authored_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default="indexing")  # indexing|indexed|failed
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    persona: Mapped["Persona"] = relationship(back_populates="documents")  # noqa: F821
