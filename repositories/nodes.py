"""Append-only versioned squad nodes. Editing a node means calling
insert_node_version() — there is no update function on purpose; every
change is a new row, so the full history is always in the table.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import func, insert, select

from models import SquadNode
from repositories._helpers import row_to_dict, rows_to_dicts


def get_latest_nodes_for_squad(session, squad_id: str) -> list[dict]:
    """The current (highest-version) row for every node_key in this squad."""
    rows = session.execute(
        select(SquadNode)
        .where(SquadNode.squad_id == squad_id)
        .distinct(SquadNode.node_key)
        .order_by(SquadNode.node_key, SquadNode.version.desc())
    ).scalars().all()
    return rows_to_dicts(rows)


def get_latest_node(session, squad_id: str, node_key: str) -> Optional[dict]:
    row = session.execute(
        select(SquadNode)
        .where(SquadNode.squad_id == squad_id, SquadNode.node_key == node_key)
        .order_by(SquadNode.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    return row_to_dict(row)


def insert_node_version(session, squad_id: str, node_key: str, **fields) -> dict:
    """Insert the next version of a node. `fields` are SquadNode columns
    (role_message, task_messages, functions, pre_actions, post_actions,
    context_strategy, respond_immediately, is_start)."""
    current_max = session.execute(
        select(func.max(SquadNode.version)).where(
            SquadNode.squad_id == squad_id, SquadNode.node_key == node_key
        )
    ).scalar()
    node = session.execute(
        insert(SquadNode)
        .values(squad_id=squad_id, node_key=node_key, version=(current_max or 0) + 1, **fields)
        .returning(SquadNode)
    ).scalar_one()
    return row_to_dict(node)
