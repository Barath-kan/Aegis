from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# NOTE: do NOT import models here. Models import Base from this module, so
# importing them back creates a circular import that only manifests depending
# on which module is imported first: the test harness imports app.db.base
# early (cycle resolves), but uvicorn imports app.api.deps first (cycle
# raises ImportError at boot). Model registration for create_all/Alembic
# lives in app.models.__init__ instead, imported where metadata is needed.
