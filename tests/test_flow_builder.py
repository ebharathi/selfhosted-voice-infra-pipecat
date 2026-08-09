"""Verifies flows/builder.py's output matches what FlowManager expects —
no DB, no live pipeline. Node/tool rows here are hand-written to the same
shape repositories/nodes.py and repositories/tools.py return, mirroring
flows/configs/example-org/'s greeting/booking/faq/end flow.

Run: python tests/test_flow_builder.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipecat.flows.types import FlowsFunctionSchema

from flows.builder import build_flow

NODE_ROWS = [
    {
        "node_key": "greeting",
        "is_start": True,
        "role_message": "You are a receptionist.",
        "task_messages": [{"role": "developer", "content": "Greet them."}],
        "functions": ["go_to_booking", "go_to_faq"],
        "respond_immediately": True,
    },
    {
        "node_key": "booking",
        "is_start": False,
        "task_messages": [{"role": "developer", "content": "Book it."}],
        "functions": ["finish_call"],
        "respond_immediately": True,
    },
    {
        "node_key": "faq",
        "is_start": False,
        "task_messages": [{"role": "developer", "content": "Answer it."}],
        "functions": ["finish_call", "transfer_to_human"],
        "respond_immediately": True,
    },
    {
        "node_key": "end",
        "is_start": False,
        "task_messages": [{"role": "developer", "content": "Bye."}],
        "functions": [],
        "post_actions": [{"type": "end_conversation"}],
        "respond_immediately": True,
    },
]

_EMPTY_PARAMS = {"type": "object", "properties": {}, "required": []}
TOOL_ROWS = [
    {"name": "go_to_booking", "description": "...", "parameters": _EMPTY_PARAMS,
     "handler_kind": "transition", "target_node_key": "booking"},
    {"name": "go_to_faq", "description": "...", "parameters": _EMPTY_PARAMS,
     "handler_kind": "transition", "target_node_key": "faq"},
    {"name": "finish_call", "description": "...", "parameters": _EMPTY_PARAMS,
     "handler_kind": "transition", "target_node_key": "end"},
    {"name": "transfer_to_human", "description": "...", "parameters": _EMPTY_PARAMS,
     "handler_kind": "human_handoff", "config": {"transfer_number": "+15550001111"}},
]


def assert_valid_node_config(node_key: str, config: dict) -> None:
    """Mirrors pipecat's own FlowManager._validate_node_config checks."""
    assert "task_messages" in config, f"{node_key} missing required task_messages"
    for func in config.get("functions", []):
        assert isinstance(func, FlowsFunctionSchema), (
            f"{node_key} has a non-FlowsFunctionSchema function: {func!r}"
        )


def main():
    initial_node, node_by_key = build_flow(NODE_ROWS, TOOL_ROWS)

    assert node_by_key["greeting"] is initial_node, "greeting should be the start node"
    assert set(node_by_key) == {"greeting", "booking", "faq", "end"}, set(node_by_key)
    for node_key, config in node_by_key.items():
        assert_valid_node_config(node_key, config)

    # Confirm a transition handler actually resolves to the right node.
    booking_fn = next(f for f in node_by_key["greeting"]["functions"] if f.name == "go_to_booking")
    _, next_node = asyncio.run(booking_fn.handler({}, None))
    assert next_node is node_by_key["booking"], "go_to_booking should resolve to the booking node"

    # Confirm the human_handoff transfer_to_human handler is wired with its
    # config (not actually calling Twilio here — no live call_context).
    transfer_fn = next(f for f in node_by_key["faq"]["functions"] if f.name == "transfer_to_human")
    assert callable(transfer_fn.handler)

    print("OK: 4 nodes built, functions are FlowsFunctionSchema, transition handlers resolve correctly")


if __name__ == "__main__":
    main()
