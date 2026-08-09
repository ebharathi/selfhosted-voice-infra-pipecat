"""call_usage (per-call cost log)

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-08-10
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "call_usage",
        sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("call_sid", sa.Text, nullable=False),
        sa.Column("organization_id", sa.Uuid, nullable=False),
        sa.Column("stt_audio_seconds", sa.Numeric, nullable=False, server_default=sa.text("0")),
        sa.Column("tts_characters", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("llm_prompt_tokens", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("llm_completion_tokens", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("cost_usd", sa.Numeric, nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], name="call_usage_organization_id_fkey"),
    )
    op.create_index("ix_call_usage_organization_id", "call_usage", ["organization_id"])


def downgrade() -> None:
    op.drop_table("call_usage")
