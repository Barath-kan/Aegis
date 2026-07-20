import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Persona(Base):
    """A preserved individual: the subject whose memories/values are ingested.

    One user (steward) can manage several personas — e.g. themselves and a
    grandparent whose archives they are digitizing.
    """

    __tablename__ = "personas"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    relationship_to_owner: Mapped[str] = mapped_column(String(100), default="self")
    birth_year: Mapped[int | None] = mapped_column(nullable=True)
    biography: Mapped[str] = mapped_column(Text, default="")
    # Free-text distillation of the persona's voice, updated as ingestion grows.
    voice_profile: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    owner: Mapped["User"] = relationship(back_populates="personas")  # noqa: F821
    documents: Mapped[list["Document"]] = relationship(  # noqa: F821
        back_populates="persona", cascade="all, delete-orphan"
    )
