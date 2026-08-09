"""End-of-call report: our own shape, not Vapi's — if you're comparing
against a Vapi migration, note their end-of-call-report schema is much
larger and tied to Vapi-hosted concepts (assistants, squads-as-Vapi-objects,
campaign metadata) that don't apply to a self-hosted setup like this one.

One constant CALL_REPORT_URL for the whole deployment (config.py); if
unset, the report is just logged, not sent.

A handoff is not a distinct event — it's an ordinary tool call whose result
happens to be None and whose purpose is moving to another node. It's
already present in `messages` like any other tool call, nothing extra
needed to capture it.
"""

from __future__ import annotations

import datetime

import requests
from loguru import logger

from config import CALL_REPORT_URL


def build_report(
    *,
    call_sid: str,
    organization_id: str,
    started_at: datetime.datetime,
    ended_reason: str,
    messages: list[dict],
) -> dict:
    ended_at = datetime.datetime.now(datetime.timezone.utc)
    return {
        "call_sid": call_sid,
        "organization_id": organization_id,
        "started_at": started_at.isoformat(),
        "ended_at": ended_at.isoformat(),
        "duration_seconds": (ended_at - started_at).total_seconds(),
        "ended_reason": ended_reason,
        "messages": messages,
    }


def send_report(report: dict) -> None:
    if not CALL_REPORT_URL:
        logger.info(
            f"End-of-call report NOT sent (CALL_REPORT_URL not set) — call_sid={report['call_sid']}"
        )
        return
    try:
        response = requests.post(CALL_REPORT_URL, json=report, timeout=10)
        response.raise_for_status()
        logger.info(f"End-of-call report sent to {CALL_REPORT_URL} — call_sid={report['call_sid']}")
    except Exception:
        logger.exception(f"Failed to send end-of-call report for call_sid={report['call_sid']}")
