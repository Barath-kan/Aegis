import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_persona
from app.db.session import get_db
from app.models.persona import Persona
from app.models.user import User
from app.schemas.persona import PersonaCreate, PersonaOut, PersonaUpdate
from app.services.ingestion import delete_document_vectors

router = APIRouter(prefix="/personas", tags=["personas"])


@router.post("", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
def create_persona(
    payload: PersonaCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Persona:
    persona = Persona(owner_id=user.id, **payload.model_dump())
    db.add(persona)
    db.commit()
    db.refresh(persona)
    return persona


@router.get("", response_model=list[PersonaOut])
def list_personas(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[Persona]:
    return list(
        db.scalars(
            select(Persona)
            .where(Persona.owner_id == user.id)
            .order_by(Persona.created_at)
        )
    )


@router.get("/{persona_id}", response_model=PersonaOut)
def get_persona(persona: Persona = Depends(get_owned_persona)) -> Persona:
    return persona


@router.patch("/{persona_id}", response_model=PersonaOut)
def update_persona(
    payload: PersonaUpdate,
    persona: Persona = Depends(get_owned_persona),
    db: Session = Depends(get_db),
) -> Persona:
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(persona, field, value)
    db.commit()
    db.refresh(persona)
    return persona


@router.delete("/{persona_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_persona(
    persona: Persona = Depends(get_owned_persona), db: Session = Depends(get_db)
) -> None:
    # Vector cleanup for all the persona's documents.
    for doc in persona.documents:
        delete_document_vectors(doc.id)
    db.delete(persona)
    db.commit()
