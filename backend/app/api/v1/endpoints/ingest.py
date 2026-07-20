import uuid
from datetime import date

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owned_persona
from app.core.config import settings
from app.core.limiter import limiter
from app.db.session import get_db
from app.models.document import Document
from app.models.persona import Persona
from app.schemas.ingest import DocumentOut, IngestAccepted, IngestTextRequest
from app.services.ingestion import delete_document_vectors, run_indexing_job

router = APIRouter(prefix="/personas/{persona_id}", tags=["ingestion"])

_READ_CHUNK = 1024 * 1024  # 1 MB


async def _read_capped(file: UploadFile, cap: int) -> bytes:
    """Stream the upload in chunks; abort the moment it exceeds the cap.
    Never buffers an unbounded body in RAM."""
    buf = bytearray()
    while True:
        chunk = await file.read(_READ_CHUNK)
        if not chunk:
            return bytes(buf)
        buf.extend(chunk)
        if len(buf) > cap:
            raise HTTPException(
                status_code=413,
                detail=f"File too large ({cap // (1024 * 1024)}MB max)",
            )


def _queue_indexing(
    background: BackgroundTasks,
    db: Session,
    persona: Persona,
    *,
    text: str,
    title: str,
    source_type: str,
    memory_tier: str,
    authored_on: date | None,
) -> IngestAccepted:
    doc = Document(
        persona_id=persona.id,
        filename=title,
        source_type=source_type,
        memory_tier=memory_tier,
        authored_on=authored_on,
        status="indexing",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    background.add_task(
        run_indexing_job,
        str(doc.id),
        str(persona.id),
        text,
        title,
        source_type,
        memory_tier,
        authored_on.isoformat() if authored_on else None,
    )
    return IngestAccepted(document=DocumentOut.model_validate(doc))


@router.post(
    "/ingest/text",
    response_model=IngestAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit(settings.RATE_LIMIT_INGEST)
def ingest_raw_text(
    request: Request,
    payload: IngestTextRequest,
    background: BackgroundTasks,
    persona: Persona = Depends(get_owned_persona),
    db: Session = Depends(get_db),
) -> IngestAccepted:
    if not payload.text.strip():
        raise HTTPException(status_code=422, detail="Text is empty")
    return _queue_indexing(
        background,
        db,
        persona,
        text=payload.text,
        title=payload.title,
        source_type=payload.source_type,
        memory_tier=payload.memory_tier,
        authored_on=payload.authored_on,
    )


@router.post(
    "/ingest/file",
    response_model=IngestAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit(settings.RATE_LIMIT_INGEST)
async def ingest_file(
    request: Request,
    background: BackgroundTasks,
    persona: Persona = Depends(get_owned_persona),
    db: Session = Depends(get_db),
    file: UploadFile = File(...),
    source_type: str = Form("journal"),
    memory_tier: str = Form("auto"),
    authored_on: date | None = Form(None),
) -> IngestAccepted:
    raw = await _read_capped(file, settings.MAX_UPLOAD_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1", errors="replace")
    if not text.strip():
        raise HTTPException(status_code=422, detail="File contains no text")
    return _queue_indexing(
        background,
        db,
        persona,
        text=text,
        title=file.filename or "upload.txt",
        source_type=source_type,
        memory_tier=memory_tier,
        authored_on=authored_on,
    )


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    persona: Persona = Depends(get_owned_persona), db: Session = Depends(get_db)
) -> list[Document]:
    return list(
        db.scalars(
            select(Document)
            .where(Document.persona_id == persona.id)
            .order_by(Document.created_at.desc())
        )
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID,  # typed: malformed IDs are 422s, never 500s
    persona: Persona = Depends(get_owned_persona),
    db: Session = Depends(get_db),
) -> None:
    doc = db.get(Document, document_id)
    if doc is None or doc.persona_id != persona.id:
        raise HTTPException(status_code=404, detail="Document not found")
    delete_document_vectors(doc.id)
    db.delete(doc)
    db.commit()
