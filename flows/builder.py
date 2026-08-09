"""Pure functions: DB rows -> pipecat NodeConfig dicts.

No DB/session access here on purpose — callers fetch rows via
repositories/{nodes,tools}.py and pass plain dicts in, so this stays
testable without a live DB (see repositories.nodes.get_latest_nodes_for_squad
/ repositories.tools.get_latest_tools_by_names).
"""

from pipecat.flows import FlowManager, NodeConfig
from pipecat.flows.types import ContextStrategy, ContextStrategyConfig, FlowsFunctionSchema

from flows.handlers import CUSTOM_TOOL_HANDLERS, make_transition_handler


def _function_schema_from_tool(tool_row: dict, node_by_key: dict[str, NodeConfig]) -> FlowsFunctionSchema:
    params = tool_row.get("parameters") or {"type": "object", "properties": {}, "required": []}

    if tool_row["handler_kind"] == "transition":
        handler = make_transition_handler(tool_row["target_node_key"], node_by_key)
    elif tool_row["handler_kind"] == "custom":
        # missing entry = loud KeyError, not silent no-op
        make_handler = CUSTOM_TOOL_HANDLERS[tool_row["name"]]
        handler = make_handler(tool_row.get("config") or {})
    else:
        raise ValueError(f"Unknown handler_kind {tool_row['handler_kind']!r} for tool {tool_row['name']!r}")

    return FlowsFunctionSchema(
        name=tool_row["name"],
        description=tool_row["description"],
        properties=params.get("properties", {}),
        required=params.get("required", []),
        handler=handler,
    )


def build_flow(node_rows: list[dict], tool_rows: list[dict]) -> tuple[NodeConfig, dict[str, NodeConfig]]:
    """Build every node in a squad into pipecat NodeConfigs.

    Args:
        node_rows: latest version of every node in the squad, e.g. from
            repositories.nodes.get_latest_nodes_for_squad().
        tool_rows: the tools referenced by those nodes' `functions`, e.g.
            from repositories.tools.get_latest_tools_by_names(session,
            organization_id, names=<union of every node's functions list>).

    Returns:
        (initial_node, node_by_key) — pass initial_node to
        FlowManager.initialize(); node_by_key is exposed for tests/debugging.
    """
    tools_by_name = {t["name"]: t for t in tool_rows}
    node_by_key: dict[str, NodeConfig] = {}

    for node_row in node_rows:
        functions = [
            _function_schema_from_tool(tools_by_name[name], node_by_key)
            for name in node_row.get("functions", [])
        ]
        config: NodeConfig = {
            "name": node_row["node_key"],
            "task_messages": node_row["task_messages"],
            "functions": functions,
            "respond_immediately": node_row.get("respond_immediately", True),
        }
        if node_row.get("role_message"):
            config["role_message"] = node_row["role_message"]
        if node_row.get("pre_actions"):
            config["pre_actions"] = node_row["pre_actions"]
        if node_row.get("post_actions"):
            config["post_actions"] = node_row["post_actions"]
        if node_row.get("context_strategy"):
            config["context_strategy"] = ContextStrategyConfig(
                strategy=ContextStrategy(node_row["context_strategy"])
            )
        node_by_key[node_row["node_key"]] = config

    start_nodes = [n for n in node_rows if n.get("is_start")]
    if not start_nodes:
        raise ValueError("No node has is_start=True — can't determine the flow's entry point")
    if len(start_nodes) > 1:
        raise ValueError(
            f"Multiple nodes marked is_start=True: {[n['node_key'] for n in start_nodes]}"
        )
    initial_node = node_by_key[start_nodes[0]["node_key"]]
    return initial_node, node_by_key
