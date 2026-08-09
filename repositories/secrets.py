"""Organization-scoped secret store (Postgres + pgcrypto). Secrets are
stored symmetrically encrypted in `organization.twilio_auth_token_enc`
(bytea) using `pgp_sym_encrypt`, decrypted on read with `pgp_sym_decrypt`.
The symmetric key comes from `config.SECRETS_ENCRYPTION_KEY`.
"""

from __future__ import annotations

from typing import Optional

from loguru import logger
from sqlalchemy import text

from config import SECRETS_ENCRYPTION_KEY


def _decrypt(session, organization_id: str, column: str) -> Optional[str]:
    if not organization_id:
        return None
    if not SECRETS_ENCRYPTION_KEY:
        logger.error(f"SECRETS_ENCRYPTION_KEY is not configured — cannot decrypt {column}")
        return None
    try:
        value = session.execute(
            text(
                f"select pgp_sym_decrypt({column}, :key) from organization "
                f"where id = :id and {column} is not null"
            ),
            {"key": SECRETS_ENCRYPTION_KEY, "id": organization_id},
        ).scalar()
    except Exception:
        logger.exception(f"failed to decrypt {column} for organization {organization_id}")
        return None
    return value.strip() if isinstance(value, str) and value.strip() else None


def get_organization_twilio_auth_token(session, organization_id: str) -> Optional[str]:
    return _decrypt(session, organization_id, "twilio_auth_token_enc")


def set_organization_twilio_auth_token(session, organization_id: str, value: Optional[str]) -> bool:
    if not organization_id or not SECRETS_ENCRYPTION_KEY:
        return False
    if value is None or not str(value).strip():
        session.execute(
            text("update organization set twilio_auth_token_enc = null where id = :id"),
            {"id": organization_id},
        )
    else:
        session.execute(
            text(
                "update organization set twilio_auth_token_enc = pgp_sym_encrypt(:val, :key) "
                "where id = :id"
            ),
            {"val": str(value).strip(), "key": SECRETS_ENCRYPTION_KEY, "id": organization_id},
        )
    return True
