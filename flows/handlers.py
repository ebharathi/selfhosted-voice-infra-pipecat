"""Tool handlers for DB-driven flows.

`'transition'` tools (pure handoffs) need zero custom code — one generic
handler here covers all of them. `'custom'` tools (real work) resolve by
name from CUSTOM_TOOL_HANDLERS below; adding one needs an actual code
change + deploy.
"""

from typing import Awaitable, Callable

from loguru import logger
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


def make_transfer_to_human_handler(config: dict) -> Callable[[dict, FlowManager], Awaitable[tuple[dict, None]]]:
    """'custom' handler: redirects the LIVE call to a real phone number via
    Twilio's REST API — unlike a 'transition' handoff, this doesn't stay in
    our pipeline at all; the call leaves Twilio's Media Stream entirely.

    `config` is this tool's per-organization config (tool.config), e.g.
    {"transfer_number": "+44..."} — set via flows/configs/ JSON, not
    hardcoded, so each organization can transfer to a different number. No
    Twilio credentials needed for the destination number itself — Twilio
    dials out to it using the credentials of the account already handling
    the call.
    """
    transfer_number = config["transfer_number"]

    async def handler(args: dict, flow_manager: FlowManager) -> tuple[dict, None]:
        call_context = getattr(flow_manager, "call_context", None)
        if not call_context:
            raise RuntimeError(
                "transfer_to_human needs flow_manager.call_context (call_sid + "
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


# name -> factory(tool_config) -> handler — same "factory closes over
# per-tool data" shape as make_transition_handler above, just keyed by the
# tool's config instead of a target_node_key. A DB row for a custom tool
# with no matching entry here is a configuration error, caught loudly
# (KeyError) in flows/builder.py rather than silently ignored.
CUSTOM_TOOL_HANDLERS: dict[str, Callable[[dict], Callable]] = {
    "transfer_to_human": make_transfer_to_human_handler,
}
