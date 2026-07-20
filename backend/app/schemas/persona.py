import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class PersonaCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    relationship_to_owner: str = "self"
    birth_year: int | None = None
    biography: str = ""


class PersonaUpdate(BaseModel):
    name: str | None = None
    relationship_to_owner: str | None = None
    birth_year: int | None = None
    biography: str | None = None
    voice_profile: str | None = None


class PersonaOut(BaseModel):
    id: uuid.UUID
    name: str
    relationship_to_owner: str
    birth_year: int | None
    biography: str
    voice_profile: str
    created_at: datetime

    model_config = {"from_attributes": True}
