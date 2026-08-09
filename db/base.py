"""Declarative base shared by every model. A single Base.metadata describes
the whole schema — used by Alembic autogenerate."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
