from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8_000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4_000)
    # Recent turns supplied by the client; server stays stateless per request.
    # Bounded to prevent context-window DoS against the local model.
    history: list[ChatMessage] = Field(default_factory=list, max_length=40)


class RetrievedMemory(BaseModel):
    text: str
    memory_tier: str
    source_type: str
    authored_on: str | None
    semantic_score: float
    final_score: float
