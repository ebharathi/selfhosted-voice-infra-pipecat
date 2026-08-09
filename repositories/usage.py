"""Per-call cost log — insert-only, one row per call. See flows/usage.py
for how the numbers are computed."""

from __future__ import annotations

from sqlalchemy import insert

from models import CallUsage
from repositories._helpers import row_to_dict


def insert_call_usage(session, *, call_sid: str, organization_id: str, **usage) -> dict:
    """`usage` are CallUsage columns (stt_audio_seconds, tts_characters,
    llm_prompt_tokens, llm_completion_tokens, cost_usd) — see
    flows.usage.UsageTracker.totals()."""
    row = session.execute(
        insert(CallUsage).values(call_sid=call_sid, organization_id=organization_id, **usage).returning(CallUsage)
    ).scalar_one()
    return row_to_dict(row)
