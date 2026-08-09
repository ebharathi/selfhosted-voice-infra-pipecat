"""Append-only versioned tools, organization-scoped. Same insert-only
philosophy as nodes.py — no update function.
"""

from __future__ import annotations

from sqlalchemy import func, insert, select

from models import Tool
from repositories._helpers import row_to_dict, rows_to_dicts


def list_latest_tools_for_organization(session, organization_id: str) -> list[dict]:
    """The current (highest-version) row for every tool this org has."""
    rows = session.execute(
        select(Tool)
        .where(Tool.organization_id == organization_id)
        .distinct(Tool.name)
        .order_by(Tool.name, Tool.version.desc())
    ).scalars().all()
    return rows_to_dicts(rows)


def get_latest_tools_by_names(session, organization_id: str, names: list[str]) -> list[dict]:
    """The current (highest-version) row for each of the given tool names."""
    if not names:
        return []
    rows = session.execute(
        select(Tool)
        .where(Tool.organization_id == organization_id, Tool.name.in_(names))
        .distinct(Tool.name)
        .order_by(Tool.name, Tool.version.desc())
    ).scalars().all()
    return rows_to_dicts(rows)


def insert_tool_version(session, organization_id: str, name: str, **fields) -> dict:
    """Insert the next version of a tool. `fields` are Tool columns
    (description, parameters, handler_kind, target_node_key, config)."""
    current_max = session.execute(
        select(func.max(Tool.version)).where(Tool.organization_id == organization_id, Tool.name == name)
    ).scalar()
    tool = session.execute(
        insert(Tool)
        .values(organization_id=organization_id, name=name, version=(current_max or 0) + 1, **fields)
        .returning(Tool)
    ).scalar_one()
    return row_to_dict(tool)
