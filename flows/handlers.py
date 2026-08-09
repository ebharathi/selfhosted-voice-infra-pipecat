"""Tool handlers for DB-driven flows.

`'transition'` tools (pure handoffs) need zero custom code — one generic
handler here covers all of them. `'human_handoff'` and `'rest_api'` are the
two kinds of "does actual work" tools — both resolve generically by
`handler_kind` (not by tool name), so any tool row using one of these kinds
works with zero code changes; only `tool.config` differs per tool/org.
"""

import asyncio
from typing import Awaitable, Callable

import requests
from loguru import logger
from requests.auth import HTTPBasicAuth
from twilio.rest import Client as TwilioClient

from pipecat.flows import FlowManager, NodeConfig


def make_transition_handler(
    target_node_key: str, node_by_key: dict[str, NodeConfig]
) -> Callable[[dict, FlowManager], Awaitable[tuple[None, NodeConfig]]]:
    """Generic 'transition' tool handler: moves to `target_node_key`.

    `node_by_key` is the same dict flows/builder.py populates for every node
    in the squad — handlers close over the dict itself (not a snapshot), so
    any target_node_key resolves correctly once the whole squad is built,
    regardless of the order nodes were constructed in.
    """

    async def handler(args: dict, flow_manager: FlowManager) -> tuple[None, NodeConfig]:
        return None, node_by_key[target_node_key]

    return handler


def make_human_handoff_handler(config: dict) -> Callable[[dict, FlowManager], Awaitable[tuple[dict, None]]]:
    """'human_handoff' handler: redirects the LIVE call to a real phone
    number via Twilio's REST API — unlike a 'transition' handoff, this
    doesn't stay in our pipeline at all; the call leaves Twilio's Media
    Stream entirely.

    `config` is this tool's per-organization config (tool.config), e.g.
    {"transfer_number": "+44..."} — set via flows/configs/ JSON, not
    hardcoded, so each organization/tool can transfer to a different
    number. No Twilio credentials needed for the destination number
    itself — Twilio dials out to it using the credentials of the account
    already handling the call.
    """
    transfer_number = config["transfer_number"]

    async def handler(args: dict, flow_manager: FlowManager) -> tuple[dict, None]:
        call_context = getattr(flow_manager, "call_context", None)
        if not call_context:
            raise RuntimeError(
                "human_handoff needs flow_manager.call_context (call_sid + "
                "Twilio credentials) — set by servers/twilio_server.py right "
                "after constructing FlowManager."
            )
        client = TwilioClient(call_context["account_sid"], call_context["auth_token"])
        client.calls(call_context["call_sid"]).update(
            twiml=f'<?xml version="1.0" encoding="UTF-8"?><Response><Dial>{transfer_number}</Dial></Response>'
        )
        logger.info(f"Transferring call {call_context['call_sid']} to {transfer_number}")
        # No next_node — nothing to transition to inside our own pipeline.
        # Twilio closes our Media Stream shortly after this redirects,
        # which ends the pipeline (and fires the end-of-call report) the
        # same way a normal hangup does.
        return {"status": "transferring"}, None

    return handler


def _auth_kwargs(auth: dict) -> dict:
    """Translate tool.config["auth"] into requests.request() kwargs.
    {"type": "none"} needs nothing; the rest map onto requests' own auth
    support rather than hand-rolling header encoding."""
    auth_type = auth.get("type", "none")
    if auth_type == "none":
        return {}
    if auth_type == "basic":
        return {"auth": HTTPBasicAuth(auth["username"], auth["password"])}
    if auth_type == "bearer":
        return {"headers": {"Authorization": f"Bearer {auth['token']}"}}
    if auth_type == "api_key":
        return {"headers": {auth.get("header_name", "X-API-Key"): auth["value"]}}
    raise ValueError(f"Unknown auth type {auth_type!r}")


def make_rest_api_handler(config: dict) -> Callable[[dict, FlowManager], Awaitable[tuple[dict, None]]]:
    """'rest_api' handler: calls an external HTTP API with the LLM's
    function-call arguments as the JSON body (POST/PUT/PATCH) or query
    params (GET/DELETE).

    `config` (tool.config): {"url", "method" (default POST), "headers"
    (optional), "auth": {"type": "none"|"basic"|"bearer"|"api_key", ...}}.
    No target_node_key — stays on the current node, same contract as
    human_handoff.
    """
    url = config["url"]
    method = config.get("method", "POST").upper()
    base_headers = dict(config.get("headers") or {})
    auth_kwargs = _auth_kwargs(config.get("auth") or {"type": "none"})
    headers = {**base_headers, **auth_kwargs.pop("headers", {})}

    async def handler(args: dict, flow_manager: FlowManager) -> tuple[dict, None]:
        request_kwargs = {"headers": headers, "timeout": 15, **auth_kwargs}
        if method in ("GET", "DELETE"):
            request_kwargs["params"] = args
        else:
            request_kwargs["json"] = args
        # requests is blocking — run off the event loop so it doesn't
        # stall audio for this (or any concurrent) call mid-turn.
        response = await asyncio.to_thread(requests.request, method, url, **request_kwargs)
        try:
            body = response.json()
        except ValueError:
            body = response.text
        if not response.ok:
            logger.warning(f"rest_api tool call to {url} failed: {response.status_code} {body}")
        return {"status_code": response.status_code, "body": body}, None

    return handler


# handler_kind -> factory(tool_config) -> handler. Resolved generically by
# kind (not tool name) — any tool row using one of these kinds works with
# zero code changes, only tool.config differs per tool/org.
HANDLER_FACTORIES: dict[str, Callable[[dict], Callable]] = {
    "human_handoff": make_human_handoff_handler,
    "rest_api": make_rest_api_handler,
}
