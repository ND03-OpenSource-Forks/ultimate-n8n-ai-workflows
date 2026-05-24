#!/usr/bin/env python3
"""
export_ir_to_n8n.py
===================

Deterministic exporter from a Universal Workflow IR JSON file to an
n8n-style workflow JSON file. This is an MVP exporter: it uses a small set
of conservative n8n node types, embeds only safe placeholders, and never
emits credentials or active workflows. The output is structurally shaped
like an n8n workflow but is NOT behaviourally validated against n8n.

Supported n8n node types (conservative whitelist):
  - n8n-nodes-base.manualTrigger
  - n8n-nodes-base.webhook
  - n8n-nodes-base.scheduleTrigger
  - n8n-nodes-base.set
  - n8n-nodes-base.if
  - n8n-nodes-base.httpRequest
  - n8n-nodes-base.code
  - n8n-nodes-base.noOp
  - n8n-nodes-base.respondToWebhook
  - n8n-nodes-base.stickyNote   (notes only)

Determinism: node IDs are derived deterministically from the workflow ID
and a stable step slug via uuid5.

CLI:
    python tools/export_ir_to_n8n.py path/to/workflow.ir.json --out path/to/output.json

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
NAMESPACE = uuid.UUID("9a5d23c4-2b8e-4f1a-9c0a-7d6e5f4b3a21")

# Map IR step.kind -> safe default n8n node type.
KIND_TO_NODE_TYPE: dict[str, str] = {
    "http": "n8n-nodes-base.httpRequest",
    "llm": "n8n-nodes-base.httpRequest",
    "code": "n8n-nodes-base.code",
    "transform": "n8n-nodes-base.set",
    "branch": "n8n-nodes-base.if",
    "merge": "n8n-nodes-base.noOp",
    "loop": "n8n-nodes-base.noOp",
    "subworkflow": "n8n-nodes-base.noOp",
    "wait": "n8n-nodes-base.noOp",
    "respond": "n8n-nodes-base.respondToWebhook",
    "sink": "n8n-nodes-base.noOp",
    "source": "n8n-nodes-base.manualTrigger",
    "unknown": "n8n-nodes-base.noOp",
}

TRIGGER_KIND_TO_NODE_TYPE: dict[str, str] = {
    "webhook": "n8n-nodes-base.webhook",
    "cron": "n8n-nodes-base.scheduleTrigger",
    "interval": "n8n-nodes-base.scheduleTrigger",
    "manual": "n8n-nodes-base.manualTrigger",
    "event": "n8n-nodes-base.manualTrigger",
    "email": "n8n-nodes-base.manualTrigger",
    "unknown": "n8n-nodes-base.manualTrigger",
}

ALLOWED_NODE_TYPES: set[str] = {
    "n8n-nodes-base.manualTrigger",
    "n8n-nodes-base.webhook",
    "n8n-nodes-base.scheduleTrigger",
    "n8n-nodes-base.set",
    "n8n-nodes-base.if",
    "n8n-nodes-base.httpRequest",
    "n8n-nodes-base.code",
    "n8n-nodes-base.noOp",
    "n8n-nodes-base.respondToWebhook",
    "n8n-nodes-base.stickyNote",
}


class ExporterError(Exception):
    """Raised when the IR is missing fields required for export."""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(text: str) -> str:
    t = (text or "").lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:48] or "node"


def stable_uuid(workflow_id: str, key: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{workflow_id}|{key}"))


def validate_ir(ir: dict[str, Any]) -> None:
    if not isinstance(ir, dict):
        raise ExporterError("IR must be a JSON object")
    for field in ("id", "name", "frameworkSource", "steps"):
        if field not in ir:
            raise ExporterError(f"IR missing required field: {field}")
    if not isinstance(ir["steps"], list):
        raise ExporterError("IR.steps must be an array")
    if not ir["steps"]:
        raise ExporterError("IR.steps is empty; need at least one step")
    seen_ids: set[str] = set()
    for s in ir["steps"]:
        if not isinstance(s, dict):
            raise ExporterError("each step must be an object")
        sid = s.get("id")
        if not sid or not isinstance(sid, str):
            raise ExporterError("each step must have a non-empty id")
        if sid in seen_ids:
            raise ExporterError(f"duplicate step id: {sid}")
        seen_ids.add(sid)
        if "kind" not in s:
            raise ExporterError(f"step {sid} missing kind")


def unique_node_name(base: str, used: set[str]) -> str:
    name = base or "Node"
    if name not in used:
        used.add(name)
        return name
    i = 2
    while f"{name} {i}" in used:
        i += 1
    new = f"{name} {i}"
    used.add(new)
    return new


def step_to_node_type(step: dict[str, Any], is_trigger_step: bool, trigger_kind: str) -> str:
    """Pick a node type for an IR step. Trigger source step uses trigger kind."""
    if is_trigger_step:
        return TRIGGER_KIND_TO_NODE_TYPE.get(trigger_kind, "n8n-nodes-base.manualTrigger")
    return KIND_TO_NODE_TYPE.get(step.get("kind", "unknown"), "n8n-nodes-base.noOp")


def default_step_name(step: dict[str, Any], is_trigger_step: bool, trigger_kind: str) -> str:
    name = (step.get("name") or "").strip()
    if name:
        return name[:64]
    if is_trigger_step:
        return {
            "webhook": "Webhook Trigger",
            "cron": "Schedule Trigger",
            "interval": "Schedule Trigger",
            "manual": "Manual Trigger",
            "event": "Manual Trigger",
            "email": "Manual Trigger",
        }.get(trigger_kind, "Manual Trigger")
    return {
        "http": "HTTP Request",
        "llm": "LLM HTTP Request",
        "code": "Code",
        "transform": "Set Fields",
        "branch": "If Condition",
        "merge": "Merge",
        "loop": "Loop (placeholder)",
        "subworkflow": "Subworkflow (placeholder)",
        "wait": "Wait (placeholder)",
        "respond": "Respond",
        "sink": "Sink",
        "source": "Source",
    }.get(step.get("kind", "unknown"), "Step")


def build_parameters(node_type: str, step: dict[str, Any], ir: dict[str, Any]) -> dict[str, Any]:
    """Safe placeholder parameters per node type. No credentials, no real URLs."""
    if node_type == "n8n-nodes-base.webhook":
        path = slugify(step.get("name") or ir.get("name") or "workflow")
        return {
            "httpMethod": "POST",
            "path": f"{path}-webhook",
            "responseMode": "responseNode",
            "options": {},
        }
    if node_type == "n8n-nodes-base.scheduleTrigger":
        return {
            "rule": {
                "interval": [
                    {"field": "hours", "hoursInterval": 24},
                ],
            },
        }
    if node_type == "n8n-nodes-base.manualTrigger":
        return {}
    if node_type == "n8n-nodes-base.httpRequest":
        path_slug = slugify(step.get("name") or "endpoint")
        return {
            "method": "POST",
            "url": f"https://api.example.invalid/{path_slug}",
            "authentication": "none",
            "sendBody": False,
            "options": {
                "timeout": 30000,
            },
            "bodyParameters": {
                "parameters": [
                    {"name": "placeholder", "value": "REPLACE_WITH_YOUR_VALUE"},
                ],
            },
        }
    if node_type == "n8n-nodes-base.code":
        return {
            "mode": "runOnceForAllItems",
            "jsCode": (
                "// Placeholder code node. Review before running.\n"
                "// Replace this with the real logic. Do not paste secrets here.\n"
                "const items = $input.all();\n"
                "return items.map((it) => ({ json: { ...it.json, processed: true } }));\n"
            ),
        }
    if node_type == "n8n-nodes-base.set":
        return {
            "values": {
                "string": [
                    {"name": "status", "value": "draft"},
                ],
            },
            "options": {},
        }
    if node_type == "n8n-nodes-base.if":
        return {
            "conditions": {
                "string": [
                    {
                        "value1": "={{$json[\"score\"]}}",
                        "operation": "isNotEmpty",
                    },
                ],
            },
        }
    if node_type == "n8n-nodes-base.respondToWebhook":
        return {
            "respondWith": "json",
            "responseBody": "{\"status\": \"ok\"}",
            "options": {},
        }
    if node_type == "n8n-nodes-base.noOp":
        return {}
    if node_type == "n8n-nodes-base.stickyNote":
        return {
            "content": step.get("params", {}).get("content", "Note"),
            "height": 160,
            "width": 320,
        }
    return {}


def export(ir: dict[str, Any]) -> dict[str, Any]:
    validate_ir(ir)
    workflow_id = ir["id"]
    workflow_name = ir.get("name") or f"Generated workflow {workflow_id[:8]}"
    trigger_kind = ((ir.get("trigger") or {}).get("kind") or "manual").lower()

    # Build nodes from steps. The first step with kind == "source" or id == "trigger"
    # is treated as the trigger. Otherwise the first step is treated as the trigger.
    steps = ir["steps"]
    trigger_idx = 0
    for i, s in enumerate(steps):
        if s.get("kind") == "source" or s.get("id") == "trigger":
            trigger_idx = i
            break

    used_names: set[str] = set()
    id_by_step_id: dict[str, dict[str, Any]] = {}  # step_id -> {"name": ..., "id": ..., "type": ...}

    nodes: list[dict[str, Any]] = []
    for i, s in enumerate(steps):
        is_trigger = (i == trigger_idx)
        node_type = step_to_node_type(s, is_trigger, trigger_kind)
        if node_type not in ALLOWED_NODE_TYPES:
            node_type = "n8n-nodes-base.noOp"
        base_name = default_step_name(s, is_trigger, trigger_kind)
        name = unique_node_name(base_name, used_names)
        node_id = stable_uuid(workflow_id, f"{s['id']}|{node_type}")
        # Deterministic positions: 240px gap horizontally, single row.
        position = [240 + i * 220, 300]
        params = build_parameters(node_type, s, ir)
        node = {
            "id": node_id,
            "name": name,
            "type": node_type,
            "typeVersion": 1,
            "position": position,
            "parameters": params,
        }
        nodes.append(node)
        id_by_step_id[s["id"]] = {"name": name, "id": node_id, "type": node_type}

    # If trigger is a webhook but there is no respondToWebhook in the chain, append one.
    has_respond = any(n["type"] == "n8n-nodes-base.respondToWebhook" for n in nodes)
    trigger_is_webhook = nodes[trigger_idx]["type"] == "n8n-nodes-base.webhook"
    if trigger_is_webhook and not has_respond:
        respond_name = unique_node_name("Respond Done", used_names)
        respond_id = stable_uuid(workflow_id, "auto-respond")
        respond_position = [240 + len(nodes) * 220, 300]
        nodes.append({
            "id": respond_id,
            "name": respond_name,
            "type": "n8n-nodes-base.respondToWebhook",
            "typeVersion": 1,
            "position": respond_position,
            "parameters": build_parameters("n8n-nodes-base.respondToWebhook", {}, ir),
        })
        # Wire the last non-respond node to this respond.
        last_step = steps[-1]
        prior = id_by_step_id[last_step["id"]]["name"]
        # We'll add this connection below by patching the IR step.next of the last step.
        # Simpler: synthesize an additional connection mapping in the connections build below.
        auto_respond_link = (prior, respond_name)
    else:
        auto_respond_link = None  # type: ignore[assignment]

    # Build connections from IR step.next.
    connections: dict[str, Any] = {}
    for s in steps:
        next_ids = s.get("next") or []
        if not isinstance(next_ids, list) or not next_ids:
            continue
        src_name = id_by_step_id[s["id"]]["name"]
        outputs: list[list[dict[str, Any]]] = []
        # For branch (n8n if), emit two outputs (true/false). For everything else, single output list.
        src_type = id_by_step_id[s["id"]]["type"]
        if src_type == "n8n-nodes-base.if" and len(next_ids) >= 2:
            for nid in next_ids[:2]:
                if nid not in id_by_step_id:
                    continue
                outputs.append([{"node": id_by_step_id[nid]["name"], "type": "main", "index": 0}])
        else:
            single: list[dict[str, Any]] = []
            for nid in next_ids:
                if nid not in id_by_step_id:
                    continue
                single.append({"node": id_by_step_id[nid]["name"], "type": "main", "index": 0})
            if single:
                outputs.append(single)
        if outputs:
            connections[src_name] = {"main": outputs}

    if auto_respond_link:
        prior, respond_name = auto_respond_link
        # Append the respond as the next-step output of the prior node.
        existing = connections.get(prior)
        new_entry = {"node": respond_name, "type": "main", "index": 0}
        if existing is None:
            connections[prior] = {"main": [[new_entry]]}
        else:
            # Append to the first output channel.
            mains = existing.get("main") or []
            if mains:
                mains[0].append(new_entry)
            else:
                mains.append([new_entry])
            existing["main"] = mains

    safety_note = {
        "id": stable_uuid(workflow_id, "safety-note"),
        "name": "Safety Note",
        "type": "n8n-nodes-base.stickyNote",
        "typeVersion": 1,
        "position": [240, 80],
        "parameters": {
            "content": (
                "Generated by Open Workflow Library prompt-to-n8n MVP. "
                "Static validation only — not behaviourally tested. "
                "All URLs and credentials are placeholders. Replace before running."
            ),
            "height": 160,
            "width": 520,
        },
    }
    nodes.insert(0, safety_note)

    workflow: dict[str, Any] = {
        "name": workflow_name,
        "nodes": nodes,
        "connections": connections,
        "settings": {
            "executionOrder": "v1",
        },
        "active": False,
        "tags": _tags_from_ir(ir),
        "meta": {
            "generator": "open-workflow-library-prompt-to-n8n-mvp",
            "generatedAt": now_iso(),
            "sourceIrId": workflow_id,
            "behaviourallyValidated": False,
            "staticValidationOnly": True,
        },
        "versionId": stable_uuid(workflow_id, "version"),
        "id": stable_uuid(workflow_id, "n8n"),
    }
    return workflow


def _tags_from_ir(ir: dict[str, Any]) -> list[dict[str, Any]]:
    tags: list[dict[str, Any]] = [
        {"name": "runtime-proof-v1"},
        {"name": "static-validation-only"},
        {"name": "generated-from-ir"},
    ]
    for t in ir.get("tags") or []:
        if isinstance(t, str) and t:
            tags.append({"name": t})
    return tags


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Export a Universal Workflow IR JSON to an n8n workflow JSON.")
    p.add_argument("ir_path", help="Path to the IR JSON file.")
    p.add_argument("--out", help="Output path for the n8n workflow JSON.", required=False)
    args = p.parse_args(argv)

    ir_path = Path(args.ir_path)
    if not ir_path.exists():
        print(f"[export] IR file not found: {ir_path}", file=sys.stderr)
        return 2

    try:
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"[export] failed to parse IR JSON: {e}", file=sys.stderr)
        return 2

    try:
        workflow = export(ir)
    except ExporterError as e:
        print(f"[export] cannot export: {e}", file=sys.stderr)
        return 2

    out_path = Path(args.out) if args.out else ir_path.with_suffix(".n8n.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(workflow, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(
        f"[export] wrote {out_path} nodes={len(workflow['nodes'])} "
        f"connections={len(workflow['connections'])}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
