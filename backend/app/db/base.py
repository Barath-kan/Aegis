from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# Import all models so Base.metadata knows about them (used by create_all / Alembic).
from app.models.user import User  # noqa: E402,F401
from app.models.persona import Persona  # noqa: E402,F401
from app.models.document import Document  # noqa: E402,F401
