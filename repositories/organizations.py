"""Organization lookups. Unlike a multi-app setup where this table might
belong to a different service, here `organization` is owned by this
project, so these just use the real ORM model directly.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import insert, select, update

from models import Organization
from repositories import secrets as secrets_repo
from repositories._helpers import _coerce, row_to_dict, rows_to_dicts

_PUBLIC_COLUMNS = ["id", "name", "twilio_phone_number", "twilio_account_id", "created_at"]


def get_organization_id_by_phone_number(session, phone_number: str) -> Optional[str]:
    row = session.execute(
        select(Organization.id).where(Organization.twilio_phone_number == phone_number)
    ).first()
    return _coerce(row[0]) if row else None


def list_organizations(session) -> list[dict]:
    """Never includes twilio_auth_token_enc — that only comes back through
    get_organization_twilio_config, which decrypts it on demand."""
    rows = session.execute(select(Organization).order_by(Organization.created_at.desc())).scalars().all()
    return rows_to_dicts(rows, columns=_PUBLIC_COLUMNS)


def get_organization(session, organization_id: str) -> Optional[dict]:
    org = session.get(Organization, organization_id)
    return row_to_dict(org, columns=_PUBLIC_COLUMNS)


def create_organization(session, name: str) -> dict:
    org = session.execute(insert(Organization).values(name=name).returning(Organization)).scalar_one()
    return row_to_dict(org, columns=_PUBLIC_COLUMNS)


def set_organization_twilio_credentials(
    session, organization_id: str, *, account_sid: str, auth_token: str, phone_number: str
) -> Optional[dict]:
    """Sets the Twilio number/account this org's calls resolve through, and
    the auth token used to act on that account's behalf (encrypted at rest
    — see repositories/secrets.py)."""
    org = session.execute(
        update(Organization)
        .where(Organization.id == organization_id)
        .values(twilio_account_id=account_sid, twilio_phone_number=phone_number)
        .returning(Organization)
    ).scalar_one_or_none()
    if not org:
        return None
    secrets_repo.set_organization_twilio_auth_token(session, organization_id, auth_token)
    return row_to_dict(org, columns=_PUBLIC_COLUMNS)


def get_organization_twilio_config(session, organization_id: str) -> Optional[dict]:
    """account_sid + decrypted auth_token + phone_number — everything
    needed to call Twilio's REST API on this organization's behalf."""
    org = session.get(Organization, organization_id)
    if not org:
        return None
    data = row_to_dict(org, columns=["id", "name", "twilio_phone_number", "twilio_account_id"])
    return {
        "organization_id": data["id"],
        "name": data["name"],
        "account_sid": data["twilio_account_id"],
        "auth_token": secrets_repo.get_organization_twilio_auth_token(session, organization_id),
        "phone_number": data["twilio_phone_number"],
    }
