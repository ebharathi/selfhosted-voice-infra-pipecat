"""Squad identity lookups. Squads aren't versioned — see nodes.py/tools.py
for the append-only versioned content (prompts, tools) a squad points to.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import insert, select, update

from models import Squad
from repositories._helpers import row_to_dict, rows_to_dicts


def list_squads_for_organization(session, organization_id: str) -> list[dict]:
    rows = session.execute(
        select(Squad).where(Squad.organization_id == organization_id).order_by(Squad.created_at.desc())
    ).scalars().all()
    return rows_to_dicts(rows)


def get_active_squad(session, organization_id: str, squad_type: str) -> Optional[dict]:
    """The organization's currently-active squad of this type (e.g. 'inbound')."""
    row = session.execute(
        select(Squad)
        .where(Squad.organization_id == organization_id, Squad.type == squad_type, Squad.is_active.is_(True))
        .limit(1)
    ).scalar_one_or_none()
    return row_to_dict(row)


def create_squad(session, organization_id: str, squad_type: str, name: Optional[str] = None) -> dict:
    """Always inserts a new row — for the admin UI's explicit 'create new'
    action, unlike upsert_squad below (which scripts/sync_flows.py needs
    to stay idempotent). Raises on the DB's partial unique index
    (organization_id, type) WHERE is_active if an active squad of this
    type already exists — caught in servers/admin_api.py as a 409.
    """
    squad = session.execute(
        insert(Squad).values(organization_id=organization_id, type=squad_type, name=name).returning(Squad)
    ).scalar_one()
    return row_to_dict(squad)


def update_squad(
    session, squad_id: str, *, squad_type: Optional[str] = None, name: Optional[str] = None, is_active: Optional[bool] = None
) -> Optional[dict]:
    """Plain UPDATE by id — squads aren't versioned, unlike nodes/tools."""
    values = {k: v for k, v in {"type": squad_type, "name": name, "is_active": is_active}.items() if v is not None}
    if not values:
        return row_to_dict(session.get(Squad, squad_id))
    squad = session.execute(update(Squad).where(Squad.id == squad_id).values(**values).returning(Squad)).scalar_one_or_none()
    return row_to_dict(squad)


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
