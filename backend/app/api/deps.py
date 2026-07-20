import uuid

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.persona import Persona
from app.models.user import User

# auto_error=False: absence of a bearer header is fine — we accept the
# httpOnly cookie as the primary credential (browser flow) and the
# Authorization header as the secondary one (API clients).
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login", auto_error=False
)

_credentials_error = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    request: Request,
    bearer: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = request.cookies.get(settings.COOKIE_NAME) or bearer
    if not token:
        raise _credentials_error

    subject = decode_access_token(token)
    if subject is None:
        raise _credentials_error

    try:
        user_id = uuid.UUID(subject)
    except ValueError:
        # Forged/garbage subject must be a 401, never a 500.
        raise _credentials_error

    user = db.get(User, user_id)
    if user is None:
        raise _credentials_error
    return user


def get_owned_persona(
    persona_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Persona:
    """Load a persona and enforce that the caller owns it.

    Every ingest/chat route goes through this, which is what guarantees
    persona-scoped isolation end to end.
    """
    persona = db.get(Persona, persona_id)
    if persona is None or persona.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Persona not found")
    return persona
