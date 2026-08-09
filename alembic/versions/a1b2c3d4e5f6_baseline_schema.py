"""baseline schema (organization, squad, squad_node, tool)

Revision ID: a1b2c3d4e5f6
Revises:
Create Date: 2026-08-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    op.create_table(
        "organization",
        sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.Text),
        sa.Column("twilio_phone_number", sa.Text),
        sa.Column("twilio_account_id", sa.Text),
        sa.Column("twilio_auth_token_enc", sa.LargeBinary),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    op.create_table(
        "squad",
        sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.Uuid, nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], name="squad_organization_id_fkey"),
    )
    op.create_index(
        "uq_squad_organization_type_active",
        "squad",
        ["organization_id", "type"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    op.create_table(
        "squad_node",
        sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("squad_id", sa.Uuid, nullable=False),
        sa.Column("node_key", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("is_start", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("role_message", sa.Text),
        sa.Column("task_messages", JSONB, nullable=False),
        sa.Column("functions", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("pre_actions", JSONB),
        sa.Column("post_actions", JSONB),
        sa.Column("context_strategy", sa.Text),
        sa.Column("respond_immediately", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["squad_id"], ["squad.id"], name="squad_node_squad_id_fkey"),
        sa.UniqueConstraint("squad_id", "node_key", "version", name="squad_node_squad_id_node_key_version_key"),
    )
    op.create_index("ix_squad_node_latest", "squad_node", ["squad_id", "node_key", sa.text("version DESC")])

    op.create_table(
        "tool",
        sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.Uuid, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column(
            "parameters",
            JSONB,
            nullable=False,
            server_default=sa.text("""'{"type":"object","properties":{},"required":[]}'::jsonb"""),
        ),
        sa.Column("handler_kind", sa.Text, nullable=False),
        sa.Column("target_node_key", sa.Text),
        sa.Column("config", JSONB),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], name="tool_organization_id_fkey"),
        sa.UniqueConstraint("organization_id", "name", "version", name="tool_organization_id_name_version_key"),
    )
    op.create_index("ix_tool_latest", "tool", ["organization_id", "name", sa.text("version DESC")])


def downgrade() -> None:
    op.drop_table("tool")
    op.drop_table("squad_node")
    op.drop_table("squad")
    op.drop_table("organization")
