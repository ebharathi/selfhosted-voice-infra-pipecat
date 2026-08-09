"""Sync flows/configs/ (JSON, git-tracked) into the DB's append-only version
tables. Git is the review/history layer, this just materializes it for fast
runtime lookup.

Run manually after merging a config change:
    python scripts/sync_flows.py

Idempotent: a JSON file whose content already matches the latest DB row is
a no-op. Editing a file and re-running inserts exactly one new version row
per changed tool/node — never updates an existing row.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db import session_scope
from repositories import nodes as nodes_repo
from repositories import squads as squads_repo
from repositories import tools as tools_repo

CONFIGS_DIR = Path(__file__).resolve().parent.parent / "flows" / "configs"

TOOL_CONTENT_FIELDS = ("description", "parameters", "handler_kind", "target_node_key", "config")
NODE_CONTENT_FIELDS = (
    "is_start",
    "role_message",
    "task_messages",
    "functions",
    "pre_actions",
    "post_actions",
    "context_strategy",
    "respond_immediately",
)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def _content_differs(new: dict, existing: dict | None, fields: tuple[str, ...]) -> bool:
    if existing is None:
        return True
    return any(new.get(field) != existing.get(field) for field in fields)


def _normalized_tool(data: dict) -> dict:
    """Apply the same defaults insert_tool_version's DB columns would, so
    comparing against a DB-read-back row (which always has defaults
    materialized) is apples-to-apples."""
    return {
        "description": data["description"],
        "parameters": data.get("parameters", {"type": "object", "properties": {}, "required": []}),
        "handler_kind": data["handler_kind"],
        "target_node_key": data.get("target_node_key"),
        "config": data.get("config"),
    }


def _normalized_node(data: dict) -> dict:
    """Same idea as _normalized_tool, for node columns."""
    return {
        "is_start": data.get("is_start", False),
        "role_message": data.get("role_message"),
        "task_messages": data["task_messages"],
        "functions": data.get("functions", []),
        "pre_actions": data.get("pre_actions"),
        "post_actions": data.get("post_actions"),
        "context_strategy": data.get("context_strategy"),
        "respond_immediately": data.get("respond_immediately", True),
    }


def sync_tools(session, organization_id: str, org_dir: Path) -> list[str]:
    changed = []
    tools_dir = org_dir / "tools"
    if not tools_dir.is_dir():
        return changed
    for tool_path in sorted(tools_dir.glob("*.json")):
        data = _load_json(tool_path)
        name = data["name"]
        normalized = _normalized_tool(data)
        latest = tools_repo.get_latest_tools_by_names(session, organization_id, [name])
        existing = latest[0] if latest else None
        if _content_differs(normalized, existing, TOOL_CONTENT_FIELDS):
            tools_repo.insert_tool_version(session, organization_id, name, **normalized)
            changed.append(f"tool:{name}")
    return changed


def sync_squad(session, organization_id: str, squad_dir: Path) -> list[str]:
    changed = []
    squad_type = squad_dir.name
    squad_meta = _load_json(squad_dir / "squad.json") if (squad_dir / "squad.json").exists() else {}
    squads_repo.upsert_squad(session, organization_id, squad_type, name=squad_meta.get("name"))
    squad = squads_repo.get_active_squad(session, organization_id, squad_type)

    nodes_dir = squad_dir / "nodes"
    if not nodes_dir.is_dir():
        return changed
    for node_path in sorted(nodes_dir.glob("*.json")):
        data = _load_json(node_path)
        node_key = data["node_key"]
        normalized = _normalized_node(data)
        existing = nodes_repo.get_latest_node(session, squad["id"], node_key)
        if _content_differs(normalized, existing, NODE_CONTENT_FIELDS):
            nodes_repo.insert_node_version(session, squad["id"], node_key, **normalized)
            changed.append(f"node:{squad_type}/{node_key}")
    return changed


def main():
    organizations = _load_json(CONFIGS_DIR / "organizations.json")
    all_changed = []

    with session_scope() as session:
        for slug, organization_id in organizations.items():
            if slug.startswith("_"):
                continue
            org_dir = CONFIGS_DIR / slug
            if not org_dir.is_dir():
                print(f"skip {slug}: no config directory")
                continue

            changed = sync_tools(session, organization_id, org_dir)

            squads_dir = org_dir / "squads"
            if squads_dir.is_dir():
                for squad_dir in sorted(squads_dir.iterdir()):
                    if squad_dir.is_dir():
                        changed += sync_squad(session, organization_id, squad_dir)

            for item in changed:
                print(f"{slug}: new version — {item}")
            all_changed.extend(changed)

    if not all_changed:
        print("nothing changed, all configs already match the latest DB versions")
    else:
        print(f"\n{len(all_changed)} new version(s) inserted")


if __name__ == "__main__":
    main()
