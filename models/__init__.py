"""SQLAlchemy models — everything lives in this project's own `public`
schema (no cross-project schema, no FK to an external app's tables — this
is a standalone service, bring your own `organization` data or use this
table as-is).
"""

import datetime
import uuid
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    Numeric,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base


class Organization(Base):
    """A tenant — one phone number, one Twilio account, one or more squads.

    Rename/extend freely if you're plugging this into an existing app with
    its own tenant table — the rest of the schema only needs `id` to exist.
    """

    __tablename__ = "organization"
    __table_args__ = (PrimaryKeyConstraint("id", name="organization_pkey"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    name: Mapped[Optional[str]] = mapped_column(Text)
    twilio_phone_number: Mapped[Optional[str]] = mapped_column(Text)
    twilio_account_id: Mapped[Optional[str]] = mapped_column(Text)
    # pgcrypto-encrypted (pgp_sym_encrypt/pgp_sym_decrypt) — see repositories/secrets.py.
    twilio_auth_token_enc: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))


class Squad(Base):
    """A squad's identity (which organization, which type — e.g.
    inbound/outbound). Not versioned — only content (nodes, tools) needs
    history, not which squads exist.
    """

    __tablename__ = "squad"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="squad_pkey"),
        ForeignKeyConstraint(["organization_id"], ["organization.id"], name="squad_organization_id_fkey"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)  # free text, not enum — open-ended
    name: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))


class SquadNode(Base):
    """One version of one node in a squad's handoff graph.

    Append-only: an edit is a new row with `version = previous + 1`, never
    an UPDATE. `node_key` is the stable slot name transition functions
    target (e.g. "greeting", "transfer_to_human"); the "current" version of
    a node is the latest row per (squad_id, node_key) — see
    repositories/nodes.py's DISTINCT ON query.
    """

    __tablename__ = "squad_node"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="squad_node_pkey"),
        ForeignKeyConstraint(["squad_id"], ["squad.id"], name="squad_node_squad_id_fkey"),
        UniqueConstraint("squad_id", "node_key", "version", name="squad_node_squad_id_node_key_version_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    squad_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    node_key: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_start: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    role_message: Mapped[Optional[str]] = mapped_column(Text)
    task_messages: Mapped[list] = mapped_column(JSONB, nullable=False)
    functions: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    pre_actions: Mapped[Optional[list]] = mapped_column(JSONB)
    post_actions: Mapped[Optional[list]] = mapped_column(JSONB)
    context_strategy: Mapped[Optional[str]] = mapped_column(Text)
    respond_immediately: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))


class Tool(Base):
    """One version of one tool definition, shared across an organization's
    squads. Same append-only versioning as SquadNode.

    `handler_kind='transition'` tools need no custom code (a generic
    handler reads `target_node_key`); `'custom'` tools resolve by `name`
    from a small Python registry (flows/handlers.py) for real work.
    `config` carries whatever a custom handler needs (e.g.
    transfer_to_human's destination number) — not shown to the LLM, unlike
    `parameters`.
    """

    __tablename__ = "tool"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="tool_pkey"),
        ForeignKeyConstraint(["organization_id"], ["organization.id"], name="tool_organization_id_fkey"),
        UniqueConstraint("organization_id", "name", "version", name="tool_organization_id_name_version_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    parameters: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("""'{"type":"object","properties":{},"required":[]}'::jsonb""")
    )
    handler_kind: Mapped[str] = mapped_column(Text, nullable=False)
    target_node_key: Mapped[Optional[str]] = mapped_column(Text)
    config: Mapped[Optional[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))


class CallUsage(Base):
    """Cost log — one row per call, written once at hangup from pipecat's
    own usage metrics (see flows/usage.py). Not versioned, just a log.
    """

    __tablename__ = "call_usage"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="call_usage_pkey"),
        ForeignKeyConstraint(["organization_id"], ["organization.id"], name="call_usage_organization_id_fkey"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    call_sid: Mapped[str] = mapped_column(Text, nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    stt_audio_seconds: Mapped[float] = mapped_column(Numeric, nullable=False, server_default=text("0"))
    tts_characters: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    llm_prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    llm_completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    cost_usd: Mapped[float] = mapped_column(Numeric, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text("now()"))
