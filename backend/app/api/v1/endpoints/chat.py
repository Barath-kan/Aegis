import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.deps import get_owned_persona
from app.core.config import settings
from app.core.limiter import limiter
from app.models.persona import Persona
from app.schemas.chat import ChatRequest
from app.services.chat import PersonaSnapshot, stream_chat
from app.services.retrieval import retrieve_memories

logger = logging.getLogger("aegis.chat")

router = APIRouter(prefix="/personas/{persona_id}", tags=["chat"])


@router.post("/chat")
@limiter.limit(settings.RATE_LIMIT_CHAT)
async def chat(
    request: Request,
    payload: ChatRequest,
    persona: Persona = Depends(get_owned_persona),
) -> StreamingResponse:
    """Streamed persona chat.

    SSE events: `sources` (retrieved memories + scores) -> `token`* -> `done`.
    Retrieval runs against the persona_id enforced by get_owned_persona,
    so cross-persona leakage is structurally impossible.
    """
    # Snapshot BEFORE streaming: the DB session closes before the body runs.
    snapshot = PersonaSnapshot(
        id=str(persona.id),
        name=persona.name,
        biography=persona.biography,
        voice_profile=persona.voice_profile,
    )

    # Embedding is CPU-bound and Qdrant I/O is sync — keep them off the loop.
    try:
        memories = await run_in_threadpool(
            retrieve_memories, persona.id, payload.message
        )
    except Exception:
        logger.exception("retrieval failed for persona %s", persona.id)
        raise HTTPException(status_code=503, detail="Memory retrieval unavailable")

    return StreamingResponse(
        stream_chat(snapshot, payload.message, payload.history, memories),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
