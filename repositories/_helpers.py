"""Shared helpers for the repository layer. Repositories return plain
dicts, not ORM objects."""

from __future__ import annotations

import uuid
from typing import Any, Dict, Iterable, Optional

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import DeclarativeBase


def _coerce(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def row_to_dict(obj: Optional[DeclarativeBase], columns: Optional[Iterable[str]] = None) -> Optional[Dict[str, Any]]:
    """Convert a model instance to a plain dict."""
    if obj is None:
        return None
    mapper = sa_inspect(obj).mapper
    names = list(columns) if columns else [c.key for c in mapper.column_attrs]
    return {name: _coerce(getattr(obj, name)) for name in names}


def rows_to_dicts(objs: Iterable[DeclarativeBase], columns: Optional[Iterable[str]] = None) -> list[Dict[str, Any]]:
    return [row_to_dict(obj, columns) for obj in objs]
