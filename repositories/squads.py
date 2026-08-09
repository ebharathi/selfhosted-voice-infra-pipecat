"""Squad identity lookups. Squads aren't versioned — see nodes.py/tools.py
for the append-only versioned content (prompts, tools) a squad points to.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import insert, select, update

from models import Squad
from repositories._helpers import row_to_dict


def get_active_squad(session, organization_id: str, squad_type: str) -> Optional[dict]:
    """The organization's currently-active squad of this type (e.g. 'inbound')."""
    row = session.execute(
        select(Squad)
        .where(Squad.organization_id == organization_id, Squad.type == squad_type, Squad.is_active.is_(True))
        .limit(1)
    ).scalar_one_or_none()
    return row_to_dict(row)


def upsert_squad(session, organization_id: str, squad_type: str, name: Optional[str] = None) -> dict:
    """Create the squad if it doesn't exist yet; update its name otherwise.

    Identity only — never touches node/tool content. Used by scripts/sync_flows.py.
    """
    existing = session.execute(
        select(Squad).where(Squad.organization_id == organization_id, Squad.type == squad_type)
    ).scalar_one_or_none()
    if existing:
        if name is not None and existing.name != name:
            existing = session.execute(
                update(Squad).where(Squad.id == existing.id).values(name=name).returning(Squad)
            ).scalar_one()
        return row_to_dict(existing)

    squad = session.execute(
        insert(Squad).values(organization_id=organization_id, type=squad_type, name=name).returning(Squad)
    ).scalar_one()
    return row_to_dict(squad)
