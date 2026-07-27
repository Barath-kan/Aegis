"""Importing this package registers every model on Base.metadata.

Kept here rather than in app.db.base to avoid a circular import: models
depend on Base, so Base must not depend on models. Anything that needs a
fully-populated metadata (Alembic autogenerate, dev create_all) imports
`app.models`.
"""
from app.models.document import Document
from app.models.persona import Persona
from app.models.user import User

__all__ = ["User", "Persona", "Document"]
