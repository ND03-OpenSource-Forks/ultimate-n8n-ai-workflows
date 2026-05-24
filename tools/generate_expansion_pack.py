#!/usr/bin/env python3
"""
generate_expansion_pack.py
==========================

Deterministic generator for Open Workflow Library Expansion Pack V0.

Produces:
  - workflows/generated/open-workflow-library-v0/<category>/<slug>/workflow.json
  - workflows/generated/open-workflow-library-v0/<category>/<slug>/workflow.ir.json
  - workflows/generated/open-workflow-library-v0/<category>/<slug>/README.md
  - catalog/generated-workflows.index.json
  - workflows/generated/open-workflow-library-v0/MANIFEST.json

Safety
------
- No real credentials, API keys, JWTs, bearer tokens, phone numbers, or URLs.
- Only the placeholder values listed in PLACEHOLDERS are used.
- The script is deterministic: re-running produces identical output.

Standard library only. Run from the repository root:
    python tools/generate_expansion_pack.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PACK_NAME = "open-workflow-library-v0"
PACK_DIR = REPO_ROOT / "workflows" / "generated" / PACK_NAME
CATALOG_PATH = REPO_ROOT / "catalog" / "generated-workflows.index.json"
MANIFEST_PATH = PACK_DIR / "MANIFEST.json"

GEN_NAMESPACE = uuid.UUID("3f8b8d2a-7c0b-4a39-9d3e-6b1a2c4d5e6f")
GEN_TIMESTAMP = "2026-05-24T00:00:00Z"

# Allowed placeholder tokens. Used to build URLs and credential refs.
PLACEHOLDERS = {
    "api_key": "YOUR_API_KEY",
    "bearer": "YOUR_BEARER_TOKEN",
    "webhook_url": "YOUR_WEBHOOK_URL",
    "email": "YOUR_EMAIL",
    "phone": "YOUR_PHONE_NUMBER",
    "crm_id": "YOUR_CRM_ACCOUNT_ID",
    "db_url": "YOUR_DATABASE_URL",
    "slack_channel": "YOUR_SLACK_CHANNEL_ID",
    "value": "REPLACE_WITH_YOUR_VALUE",
}

HEALTHCARE_CATEGORIES = {"healthcare-admin", "homecare-admin"}
HEALTHCARE_NOTICE = (
    "This workflow supports administrative operations only. "
    "It does not provide medical diagnosis, treatment advice, "
    "or replace licensed clinical judgment."
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def det_uuid(*parts: str) -> str:
    return str(uuid.uuid5(GEN_NAMESPACE, "|".join(parts)))


def slugify(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def title_to_n8n_name(title: str) -> str:
    return title


# ---------------------------------------------------------------------------
# n8n node + IR step builders
# ---------------------------------------------------------------------------


def n8n_node(
    slug: str,
    name: str,
    node_type: str,
    position: tuple[int, int],
    parameters: dict[str, Any] | None = None,
    type_version: int = 1,
) -> dict[str, Any]:
    return {
        "id": det_uuid(slug, "node", name),
        "name": name,
        "type": node_type,
        "typeVersion": type_version,
        "position": [int(position[0]), int(position[1])],
        "parameters": parameters or {},
    }


def connect(src: str, target: str, src_output: int = 0, target_input: int = 0) -> dict[str, Any]:
    return {
        "src": src,
        "target": target,
        "src_output": src_output,
        "target_input": target_input,
    }


def build_connections(edges: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    grouped: dict[str, dict[int, list[dict[str, Any]]]] = {}
    for e in edges:
        grouped.setdefault(e["src"], {}).setdefault(e["src_output"], []).append(
            {"node": e["target"], "type": "main", "index": e["target_input"]}
        )
    for src, outputs in grouped.items():
        max_out = max(outputs.keys())
        main_arr: list[list[dict[str, Any]]] = []
        for i in range(max_out + 1):
            main_arr.append(outputs.get(i, []))
        out[src] = {"main": main_arr}
    return out


def ir_step(
    step_id: str,
    kind: str,
    name: str,
    framework_node_type: str,
    next_ids: list[str],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": step_id,
        "kind": kind,
        "name": name,
        "frameworkNodeType": framework_node_type,
        "params": params or {},
        "next": next_ids,
    }


# ---------------------------------------------------------------------------
# Pattern builders
# ---------------------------------------------------------------------------
# Each builder returns: (nodes, edges, ir_steps, trigger_kind, has_webhook,
# has_code, integrations_extra, summary_lines)
#
# All patterns produce ≥ 4 nodes and include at least one branch or transform.


def _http_params(label: str, method: str = "POST") -> dict[str, Any]:
    return {
        "method": method,
        "url": f"https://api.example.com/{label}",
        "authentication": "genericCredentialType",
        "options": {},
        "sendBody": method != "GET",
        "bodyParameters": {
            "parameters": [
                {"name": "placeholder", "value": PLACEHOLDERS["value"]}
            ]
        } if method != "GET" else {},
    }


def _set_params(fields: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "keepOnlySet": False,
        "values": {
            "string": [{"name": n, "value": v} for n, v in fields]
        },
        "options": {},
    }


def _if_params(left: str = "={{$json[\"input\"]}}", op: str = "isNotEmpty") -> dict[str, Any]:
    return {
        "conditions": {
            "string": [
                {
                    "value1": left,
                    "operation": op,
                }
            ]
        },
    }


def _code_params(comment: str) -> dict[str, Any]:
    body = (
        f"// {comment}\n"
        "const items = $input.all();\n"
        "return items.map((it) => ({ json: { ...it.json, processed: true } }));\n"
    )
    return {"jsCode": body, "mode": "runOnceForAllItems"}


def _respond_params(body_label: str) -> dict[str, Any]:
    return {
        "respondWith": "json",
        "responseBody": json.dumps({"status": body_label}),
        "options": {},
    }


def _webhook_params(path: str) -> dict[str, Any]:
    return {
        "httpMethod": "POST",
        "path": path,
        "responseMode": "responseNode",
        "options": {},
    }


def _schedule_params() -> dict[str, Any]:
    return {
        "rule": {
            "interval": [
                {"field": "hours", "hoursInterval": 1}
            ]
        }
    }


def pattern_webhook_intake_validate(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Webhook Trigger", "n8n-nodes-base.webhook", (240, 300),
                _webhook_params(f"{slug}-intake"), type_version=1),
        n8n_node(slug, "Normalize Input", "n8n-nodes-base.set", (460, 300),
                 _set_params([("input", "={{$json[\"body\"]}}"), ("source", label)])),
        n8n_node(slug, "Validate Input", "n8n-nodes-base.if", (680, 300),
                 _if_params()),
        n8n_node(slug, "Forward To Service", "n8n-nodes-base.httpRequest", (900, 200),
                 _http_params(f"{slug}/forward")),
        n8n_node(slug, "Respond Success", "n8n-nodes-base.respondToWebhook", (1120, 200),
                 _respond_params("accepted")),
        n8n_node(slug, "Respond Invalid", "n8n-nodes-base.respondToWebhook", (900, 420),
                 _respond_params("invalid")),
    ]
    edges = [
        connect("Webhook Trigger", "Normalize Input"),
        connect("Normalize Input", "Validate Input"),
        connect("Validate Input", "Forward To Service", src_output=0),
        connect("Validate Input", "Respond Invalid", src_output=1),
        connect("Forward To Service", "Respond Success"),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Webhook Trigger", "n8n-nodes-base.webhook", ["normalize"]),
        ir_step("normalize", "transform", "Normalize Input", "n8n-nodes-base.set", ["validate"]),
        ir_step("validate", "branch", "Validate Input", "n8n-nodes-base.if", ["forward", "respond_invalid"]),
        ir_step("forward", "http", "Forward To Service", "n8n-nodes-base.httpRequest", ["respond_ok"]),
        ir_step("respond_ok", "respond", "Respond Success", "n8n-nodes-base.respondToWebhook", []),
        ir_step("respond_invalid", "respond", "Respond Invalid", "n8n-nodes-base.respondToWebhook", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "webhook", "has_webhook": True, "has_code": False,
        "summary": [
            "Receive payload via webhook",
            "Normalize and validate input fields",
            "Forward valid payloads to the downstream service",
            "Respond with success or invalid status",
        ],
    }


def pattern_schedule_fetch_aggregate(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Hourly Schedule", "n8n-nodes-base.scheduleTrigger", (240, 300),
                 _schedule_params()),
        n8n_node(slug, "Fetch Records", "n8n-nodes-base.httpRequest", (460, 300),
                 _http_params(f"{slug}/list", method="GET")),
        n8n_node(slug, "Aggregate Results", "n8n-nodes-base.code", (680, 300),
                 _code_params(f"Aggregate fetched records for {label}.")),
        n8n_node(slug, "Has Results", "n8n-nodes-base.if", (900, 300),
                 _if_params(left="={{$json[\"count\"]}}", op="largerEqual")),
        n8n_node(slug, "Notify Channel", "n8n-nodes-base.httpRequest", (1120, 200),
                 _http_params(f"{slug}/notify")),
        n8n_node(slug, "No Work", "n8n-nodes-base.noOp", (1120, 420), {}),
    ]
    edges = [
        connect("Hourly Schedule", "Fetch Records"),
        connect("Fetch Records", "Aggregate Results"),
        connect("Aggregate Results", "Has Results"),
        connect("Has Results", "Notify Channel", src_output=0),
        connect("Has Results", "No Work", src_output=1),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Hourly Schedule", "n8n-nodes-base.scheduleTrigger", ["fetch"]),
        ir_step("fetch", "http", "Fetch Records", "n8n-nodes-base.httpRequest", ["aggregate"]),
        ir_step("aggregate", "code", "Aggregate Results", "n8n-nodes-base.code", ["check"]),
        ir_step("check", "branch", "Has Results", "n8n-nodes-base.if", ["notify", "noop"]),
        ir_step("notify", "http", "Notify Channel", "n8n-nodes-base.httpRequest", []),
        ir_step("noop", "sink", "No Work", "n8n-nodes-base.noOp", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "cron", "has_webhook": False, "has_code": True,
        "summary": [
            "Run on an hourly schedule",
            "Fetch the latest records from the source service",
            "Aggregate and inspect the result set",
            "Notify a channel when work is available, otherwise stop",
        ],
    }


def pattern_manual_sample_transform_store(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Manual Trigger", "n8n-nodes-base.manualTrigger", (240, 300), {}),
        n8n_node(slug, "Sample Input", "n8n-nodes-base.set", (460, 300),
                 _set_params([("subject", label), ("ref", PLACEHOLDERS["value"])])),
        n8n_node(slug, "Lookup External", "n8n-nodes-base.httpRequest", (680, 300),
                 _http_params(f"{slug}/lookup", method="GET")),
        n8n_node(slug, "Transform Payload", "n8n-nodes-base.code", (900, 300),
                 _code_params(f"Transform lookup result for {label}.")),
        n8n_node(slug, "Store Record", "n8n-nodes-base.httpRequest", (1120, 300),
                 _http_params(f"{slug}/store")),
        n8n_node(slug, "Done", "n8n-nodes-base.noOp", (1340, 300), {}),
    ]
    edges = [
        connect("Manual Trigger", "Sample Input"),
        connect("Sample Input", "Lookup External"),
        connect("Lookup External", "Transform Payload"),
        connect("Transform Payload", "Store Record"),
        connect("Store Record", "Done"),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Manual Trigger", "n8n-nodes-base.manualTrigger", ["sample"]),
        ir_step("sample", "transform", "Sample Input", "n8n-nodes-base.set", ["lookup"]),
        ir_step("lookup", "http", "Lookup External", "n8n-nodes-base.httpRequest", ["transform"]),
        ir_step("transform", "code", "Transform Payload", "n8n-nodes-base.code", ["store"]),
        ir_step("store", "http", "Store Record", "n8n-nodes-base.httpRequest", ["done"]),
        ir_step("done", "sink", "Done", "n8n-nodes-base.noOp", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "manual", "has_webhook": False, "has_code": True,
        "summary": [
            "Trigger manually with a sample payload",
            "Look up an external record by reference",
            "Transform the response into the target shape",
            "Store the transformed record downstream",
        ],
    }


def pattern_webhook_form_crm_create(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Form Webhook", "n8n-nodes-base.webhook", (240, 300),
                 _webhook_params(f"{slug}-form")),
        n8n_node(slug, "Normalize Form", "n8n-nodes-base.set", (460, 300),
                 _set_params([("source", label), ("input", "={{$json[\"body\"]}}")])),
        n8n_node(slug, "Required Fields", "n8n-nodes-base.if", (680, 300),
                 _if_params()),
        n8n_node(slug, "Create CRM Record", "n8n-nodes-base.httpRequest", (900, 200),
                 _http_params(f"{slug}/crm-create")),
        n8n_node(slug, "Notify Owner", "n8n-nodes-base.httpRequest", (1120, 200),
                 _http_params(f"{slug}/notify-owner")),
        n8n_node(slug, "Respond OK", "n8n-nodes-base.respondToWebhook", (1340, 200),
                 _respond_params("created")),
        n8n_node(slug, "Respond Missing", "n8n-nodes-base.respondToWebhook", (900, 420),
                 _respond_params("missing-fields")),
    ]
    edges = [
        connect("Form Webhook", "Normalize Form"),
        connect("Normalize Form", "Required Fields"),
        connect("Required Fields", "Create CRM Record", src_output=0),
        connect("Required Fields", "Respond Missing", src_output=1),
        connect("Create CRM Record", "Notify Owner"),
        connect("Notify Owner", "Respond OK"),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Form Webhook", "n8n-nodes-base.webhook", ["normalize"]),
        ir_step("normalize", "transform", "Normalize Form", "n8n-nodes-base.set", ["check"]),
        ir_step("check", "branch", "Required Fields", "n8n-nodes-base.if", ["create", "respond_missing"]),
        ir_step("create", "http", "Create CRM Record", "n8n-nodes-base.httpRequest", ["notify"]),
        ir_step("notify", "http", "Notify Owner", "n8n-nodes-base.httpRequest", ["respond_ok"]),
        ir_step("respond_ok", "respond", "Respond OK", "n8n-nodes-base.respondToWebhook", []),
        ir_step("respond_missing", "respond", "Respond Missing", "n8n-nodes-base.respondToWebhook", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "webhook", "has_webhook": True, "has_code": False,
        "summary": [
            "Receive form submission via webhook",
            "Normalize the payload and check required fields",
            "On valid input, create a CRM record and notify the owner",
            "Respond with created or missing-fields status",
        ],
    }


def pattern_schedule_digest_format(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Daily Schedule", "n8n-nodes-base.scheduleTrigger", (240, 300),
                 _schedule_params()),
        n8n_node(slug, "List Items", "n8n-nodes-base.httpRequest", (460, 300),
                 _http_params(f"{slug}/list", method="GET")),
        n8n_node(slug, "Filter And Format", "n8n-nodes-base.code", (680, 300),
                 _code_params(f"Filter and format digest for {label}.")),
        n8n_node(slug, "Non Empty", "n8n-nodes-base.if", (900, 300),
                 _if_params(left="={{$json[\"items\"]}}")),
        n8n_node(slug, "Send Digest", "n8n-nodes-base.httpRequest", (1120, 200),
                 _http_params(f"{slug}/send-digest")),
        n8n_node(slug, "Nothing To Send", "n8n-nodes-base.noOp", (1120, 420), {}),
    ]
    edges = [
        connect("Daily Schedule", "List Items"),
        connect("List Items", "Filter And Format"),
        connect("Filter And Format", "Non Empty"),
        connect("Non Empty", "Send Digest", src_output=0),
        connect("Non Empty", "Nothing To Send", src_output=1),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Daily Schedule", "n8n-nodes-base.scheduleTrigger", ["list"]),
        ir_step("list", "http", "List Items", "n8n-nodes-base.httpRequest", ["format"]),
        ir_step("format", "code", "Filter And Format", "n8n-nodes-base.code", ["check"]),
        ir_step("check", "branch", "Non Empty", "n8n-nodes-base.if", ["send", "skip"]),
        ir_step("send", "http", "Send Digest", "n8n-nodes-base.httpRequest", []),
        ir_step("skip", "sink", "Nothing To Send", "n8n-nodes-base.noOp", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "cron", "has_webhook": False, "has_code": True,
        "summary": [
            "Run on a recurring schedule",
            "Fetch and filter items for the digest",
            "Format a human-readable digest",
            "Send the digest when there is content, otherwise stop",
        ],
    }


def pattern_webhook_enrich_score_branch(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Score Webhook", "n8n-nodes-base.webhook", (240, 300),
                 _webhook_params(f"{slug}-score")),
        n8n_node(slug, "Enrich From Source", "n8n-nodes-base.httpRequest", (460, 300),
                 _http_params(f"{slug}/enrich", method="GET")),
        n8n_node(slug, "Score Record", "n8n-nodes-base.code", (680, 300),
                 _code_params(f"Score record for {label}.")),
        n8n_node(slug, "High Score", "n8n-nodes-base.if", (900, 300),
                 _if_params(left="={{$json[\"score\"]}}", op="largerEqual")),
        n8n_node(slug, "Update High Path", "n8n-nodes-base.httpRequest", (1120, 200),
                 _http_params(f"{slug}/route-high")),
        n8n_node(slug, "Update Low Path", "n8n-nodes-base.httpRequest", (1120, 420),
                 _http_params(f"{slug}/route-low")),
        n8n_node(slug, "Merge Paths", "n8n-nodes-base.merge", (1340, 300),
                 {"mode": "append"}),
        n8n_node(slug, "Respond Done", "n8n-nodes-base.respondToWebhook", (1560, 300),
                 _respond_params("scored")),
    ]
    edges = [
        connect("Score Webhook", "Enrich From Source"),
        connect("Enrich From Source", "Score Record"),
        connect("Score Record", "High Score"),
        connect("High Score", "Update High Path", src_output=0),
        connect("High Score", "Update Low Path", src_output=1),
        connect("Update High Path", "Merge Paths", target_input=0),
        connect("Update Low Path", "Merge Paths", target_input=1),
        connect("Merge Paths", "Respond Done"),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Score Webhook", "n8n-nodes-base.webhook", ["enrich"]),
        ir_step("enrich", "http", "Enrich From Source", "n8n-nodes-base.httpRequest", ["score"]),
        ir_step("score", "code", "Score Record", "n8n-nodes-base.code", ["branch"]),
        ir_step("branch", "branch", "High Score", "n8n-nodes-base.if", ["high", "low"]),
        ir_step("high", "http", "Update High Path", "n8n-nodes-base.httpRequest", ["merge"]),
        ir_step("low", "http", "Update Low Path", "n8n-nodes-base.httpRequest", ["merge"]),
        ir_step("merge", "merge", "Merge Paths", "n8n-nodes-base.merge", ["respond"]),
        ir_step("respond", "respond", "Respond Done", "n8n-nodes-base.respondToWebhook", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "webhook", "has_webhook": True, "has_code": True,
        "summary": [
            "Receive a record to be scored via webhook",
            "Enrich it from an external source",
            "Compute a score and branch on high vs low",
            "Update the appropriate downstream path and respond",
        ],
    }


def pattern_schedule_status_alert(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Status Schedule", "n8n-nodes-base.scheduleTrigger", (240, 300),
                 _schedule_params()),
        n8n_node(slug, "Check Status", "n8n-nodes-base.httpRequest", (460, 300),
                 _http_params(f"{slug}/status", method="GET")),
        n8n_node(slug, "Status OK", "n8n-nodes-base.if", (680, 300),
                 _if_params(left="={{$json[\"status\"]}}")),
        n8n_node(slug, "Healthy", "n8n-nodes-base.noOp", (900, 200), {}),
        n8n_node(slug, "Build Alert", "n8n-nodes-base.code", (900, 420),
                 _code_params(f"Build alert message for {label}.")),
        n8n_node(slug, "Send Alert", "n8n-nodes-base.httpRequest", (1120, 420),
                 _http_params(f"{slug}/alert")),
    ]
    edges = [
        connect("Status Schedule", "Check Status"),
        connect("Check Status", "Status OK"),
        connect("Status OK", "Healthy", src_output=0),
        connect("Status OK", "Build Alert", src_output=1),
        connect("Build Alert", "Send Alert"),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Status Schedule", "n8n-nodes-base.scheduleTrigger", ["check"]),
        ir_step("check", "http", "Check Status", "n8n-nodes-base.httpRequest", ["branch"]),
        ir_step("branch", "branch", "Status OK", "n8n-nodes-base.if", ["healthy", "build_alert"]),
        ir_step("healthy", "sink", "Healthy", "n8n-nodes-base.noOp", []),
        ir_step("build_alert", "code", "Build Alert", "n8n-nodes-base.code", ["send_alert"]),
        ir_step("send_alert", "http", "Send Alert", "n8n-nodes-base.httpRequest", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "cron", "has_webhook": False, "has_code": True,
        "summary": [
            "Poll the target status on a schedule",
            "Branch on healthy vs unhealthy state",
            "Build an alert payload on failure",
            "Send the alert to the configured channel",
        ],
    }


def pattern_webhook_idempotent(slug: str, label: str) -> dict[str, Any]:
    nodes = [
        n8n_node(slug, "Action Webhook", "n8n-nodes-base.webhook", (240, 300),
                 _webhook_params(f"{slug}-action")),
        n8n_node(slug, "Compute Idempotency Key", "n8n-nodes-base.code", (460, 300),
                 _code_params(f"Compute idempotency key for {label}.")),
        n8n_node(slug, "Already Processed", "n8n-nodes-base.if", (680, 300),
                 _if_params(left="={{$json[\"existing\"]}}")),
        n8n_node(slug, "Respond Duplicate", "n8n-nodes-base.respondToWebhook", (900, 200),
                 _respond_params("duplicate")),
        n8n_node(slug, "Apply Action", "n8n-nodes-base.httpRequest", (900, 420),
                 _http_params(f"{slug}/apply")),
        n8n_node(slug, "Confirm Action", "n8n-nodes-base.httpRequest", (1120, 420),
                 _http_params(f"{slug}/confirm")),
        n8n_node(slug, "Respond Applied", "n8n-nodes-base.respondToWebhook", (1340, 420),
                 _respond_params("applied")),
    ]
    edges = [
        connect("Action Webhook", "Compute Idempotency Key"),
        connect("Compute Idempotency Key", "Already Processed"),
        connect("Already Processed", "Respond Duplicate", src_output=0),
        connect("Already Processed", "Apply Action", src_output=1),
        connect("Apply Action", "Confirm Action"),
        connect("Confirm Action", "Respond Applied"),
    ]
    ir_steps = [
        ir_step("trigger", "source", "Action Webhook", "n8n-nodes-base.webhook", ["idempotency"]),
        ir_step("idempotency", "code", "Compute Idempotency Key", "n8n-nodes-base.code", ["check"]),
        ir_step("check", "branch", "Already Processed", "n8n-nodes-base.if", ["dup", "apply"]),
        ir_step("dup", "respond", "Respond Duplicate", "n8n-nodes-base.respondToWebhook", []),
        ir_step("apply", "http", "Apply Action", "n8n-nodes-base.httpRequest", ["confirm"]),
        ir_step("confirm", "http", "Confirm Action", "n8n-nodes-base.httpRequest", ["respond_ok"]),
        ir_step("respond_ok", "respond", "Respond Applied", "n8n-nodes-base.respondToWebhook", []),
    ]
    return {
        "nodes": nodes, "edges": edges, "ir_steps": ir_steps,
        "trigger_kind": "webhook", "has_webhook": True, "has_code": True,
        "summary": [
            "Receive an action request via webhook",
            "Compute an idempotency key for the payload",
            "Skip duplicates and respond fast",
            "Apply the action, confirm, and respond with applied status",
        ],
    }


PATTERN_BUILDERS = [
    ("webhook-intake-validate", pattern_webhook_intake_validate),
    ("schedule-fetch-aggregate", pattern_schedule_fetch_aggregate),
    ("manual-sample-transform-store", pattern_manual_sample_transform_store),
    ("webhook-form-crm-create", pattern_webhook_form_crm_create),
    ("schedule-digest-format", pattern_schedule_digest_format),
    ("webhook-enrich-score-branch", pattern_webhook_enrich_score_branch),
    ("schedule-status-alert", pattern_schedule_status_alert),
    ("webhook-idempotent-action", pattern_webhook_idempotent),
]


# ---------------------------------------------------------------------------
# Category topics
# ---------------------------------------------------------------------------
# Each topic = (slug_part, title, [integrations])
# Integrations are symbolic labels — not real service URLs or keys.
# 20 topics per category × 21 categories = 420 workflows.

T = list[tuple[str, str, list[str]]]


CATEGORY_TOPICS: dict[str, T] = {
    "sales": [
        ("new-lead-intake-router", "New Lead Intake Router", ["crm", "slack"]),
        ("deal-stage-change-notifier", "Deal Stage Change Notifier", ["crm", "slack"]),
        ("pipeline-weekly-digest", "Pipeline Weekly Digest", ["crm", "email"]),
        ("stalled-deal-monitor", "Stalled Deal Monitor", ["crm", "slack"]),
        ("quote-follow-up-reminder", "Quote Follow-Up Reminder", ["crm", "email"]),
        ("contact-sync-to-spreadsheet", "Contact Sync To Spreadsheet", ["crm", "sheets"]),
        ("lost-deal-feedback-fanout", "Lost Deal Feedback Fan-Out", ["crm", "slack", "email"]),
        ("inbound-demo-request-router", "Inbound Demo Request Router", ["crm", "calendar"]),
        ("renewal-watch-checklist", "Renewal Watch Checklist", ["crm", "slack"]),
        ("commission-discrepancy-escalation", "Commission Discrepancy Escalation", ["crm", "email"]),
        ("daily-activity-rollup", "Daily Activity Rollup", ["crm", "email"]),
        ("duplicate-contact-sweep", "Duplicate Contact Sweep", ["crm"]),
        ("enrichment-lookup-on-new-lead", "Enrichment Lookup On New Lead", ["crm", "enrichment"]),
        ("auto-tagger-account-tier", "Auto-Tagger Account Tier", ["crm"]),
        ("sla-response-breach-alert", "SLA Response Breach Alert", ["crm", "slack"]),
        ("stale-opportunity-archival", "Stale Opportunity Archival", ["crm"]),
        ("new-account-onboarding-trigger", "New Account Onboarding Trigger", ["crm", "email"]),
        ("nps-survey-response-router", "NPS Survey Response Router", ["survey", "crm", "slack"]),
        ("territory-assignment-broadcast", "Territory Assignment Broadcast", ["crm", "slack"]),
        ("crm-integration-health-probe", "CRM Integration Health Probe", ["crm"]),
    ],
    "marketing": [
        ("campaign-launch-notifier", "Campaign Launch Notifier", ["marketing-platform", "slack"]),
        ("utm-tagged-link-intake", "UTM-Tagged Link Intake", ["analytics"]),
        ("weekly-campaign-digest", "Weekly Campaign Digest", ["marketing-platform", "email"]),
        ("ad-performance-monitor", "Ad Performance Monitor", ["ads-platform", "slack"]),
        ("abandoned-cart-follow-up", "Abandoned Cart Follow-Up", ["ecommerce", "email"]),
        ("subscriber-sync-to-list", "Subscriber Sync To List", ["esp", "crm"]),
        ("multi-channel-launch-fanout", "Multi-Channel Launch Fan-Out", ["esp", "slack", "social"]),
        ("lead-magnet-form-processor", "Lead Magnet Form Processor", ["esp", "crm"]),
        ("content-checklist-reminder", "Content Checklist Reminder", ["project-tracker", "slack"]),
        ("campaign-budget-overrun-escalation", "Campaign Budget Overrun Escalation", ["ads-platform", "slack"]),
        ("daily-engagement-summary", "Daily Engagement Summary", ["analytics", "email"]),
        ("duplicate-subscriber-sweep", "Duplicate Subscriber Sweep", ["esp"]),
        ("utm-source-enrichment", "UTM Source Enrichment", ["analytics"]),
        ("audience-segment-auto-tagger", "Audience Segment Auto-Tagger", ["esp"]),
        ("email-deliverability-breach-alert", "Email Deliverability Breach Alert", ["esp", "slack"]),
        ("expired-asset-archival", "Expired Asset Archival", ["dam"]),
        ("new-subscriber-welcome-trigger", "New Subscriber Welcome Trigger", ["esp"]),
        ("brand-mention-routing", "Brand Mention Routing", ["social-listening", "slack"]),
        ("event-rsvp-broadcast", "Event RSVP Broadcast", ["events", "slack"]),
        ("marketing-stack-health-probe", "Marketing Stack Health Probe", ["esp", "analytics"]),
    ],
    "customer-support": [
        ("inbound-ticket-router", "Inbound Ticket Router", ["helpdesk", "slack"]),
        ("priority-change-notifier", "Priority Change Notifier", ["helpdesk", "slack"]),
        ("weekly-support-digest", "Weekly Support Digest", ["helpdesk", "email"]),
        ("open-ticket-aging-monitor", "Open Ticket Aging Monitor", ["helpdesk", "slack"]),
        ("first-response-reminder", "First Response Reminder", ["helpdesk", "email"]),
        ("ticket-sync-to-warehouse", "Ticket Sync To Warehouse", ["helpdesk", "warehouse"]),
        ("ticket-escalation-fanout", "Ticket Escalation Fan-Out", ["helpdesk", "slack", "email"]),
        ("contact-form-ticket-processor", "Contact Form Ticket Processor", ["helpdesk", "email"]),
        ("post-resolution-checklist", "Post-Resolution Checklist", ["helpdesk"]),
        ("vip-customer-escalation", "VIP Customer Escalation", ["helpdesk", "slack"]),
        ("daily-csat-summary", "Daily CSAT Summary", ["helpdesk", "email"]),
        ("duplicate-ticket-sweep", "Duplicate Ticket Sweep", ["helpdesk"]),
        ("contact-enrichment-on-ticket", "Contact Enrichment On Ticket", ["helpdesk", "enrichment"]),
        ("ticket-category-auto-tagger", "Ticket Category Auto-Tagger", ["helpdesk"]),
        ("sla-breach-alert", "SLA Breach Alert", ["helpdesk", "slack"]),
        ("stale-pending-ticket-archival", "Stale Pending Ticket Archival", ["helpdesk"]),
        ("new-customer-welcome-trigger", "New Customer Welcome Trigger", ["helpdesk", "email"]),
        ("csat-survey-response-router", "CSAT Survey Response Router", ["survey", "helpdesk"]),
        ("status-page-incident-broadcast", "Status Page Incident Broadcast", ["status-page", "slack"]),
        ("helpdesk-integration-health-probe", "Helpdesk Integration Health Probe", ["helpdesk"]),
    ],
    "ecommerce": [
        ("new-order-intake-router", "New Order Intake Router", ["store", "slack"]),
        ("order-status-change-notifier", "Order Status Change Notifier", ["store", "email"]),
        ("weekly-sales-digest", "Weekly Sales Digest", ["store", "email"]),
        ("low-stock-monitor", "Low Stock Monitor", ["inventory", "slack"]),
        ("post-purchase-follow-up", "Post-Purchase Follow-Up", ["store", "email"]),
        ("orders-sync-to-spreadsheet", "Orders Sync To Spreadsheet", ["store", "sheets"]),
        ("refund-request-fanout", "Refund Request Fan-Out", ["store", "slack", "email"]),
        ("checkout-form-processor", "Checkout Form Processor", ["store", "crm"]),
        ("shipping-checklist-reminder", "Shipping Checklist Reminder", ["store", "shipping"]),
        ("chargeback-escalation", "Chargeback Escalation", ["payments", "slack"]),
        ("daily-revenue-summary", "Daily Revenue Summary", ["store", "email"]),
        ("duplicate-order-sweep", "Duplicate Order Sweep", ["store"]),
        ("customer-enrichment-on-purchase", "Customer Enrichment On Purchase", ["store", "enrichment"]),
        ("order-tag-auto-classifier", "Order Tag Auto-Classifier", ["store"]),
        ("fulfillment-sla-alert", "Fulfillment SLA Alert", ["store", "slack"]),
        ("inactive-customer-archival", "Inactive Customer Archival", ["store"]),
        ("new-customer-welcome-trigger", "New Customer Welcome Trigger", ["store", "email"]),
        ("product-review-router", "Product Review Router", ["reviews", "slack"]),
        ("flash-sale-launch-broadcast", "Flash Sale Launch Broadcast", ["store", "esp", "slack"]),
        ("store-integration-health-probe", "Store Integration Health Probe", ["store"]),
    ],
    "healthcare-admin": [
        ("patient-intake-form-routing", "Patient Intake Form Routing", ["ehr", "slack"]),
        ("referral-status-change-notifier", "Referral Status Change Notifier", ["ehr", "email"]),
        ("weekly-admin-digest", "Weekly Admin Digest", ["ehr", "email"]),
        ("missed-call-follow-up-monitor", "Missed Call Follow-Up Monitor", ["telephony", "slack"]),
        ("appointment-reminder-followup", "Appointment Reminder Follow-Up", ["scheduling", "email"]),
        ("intake-records-sync-to-warehouse", "Intake Records Sync To Warehouse", ["ehr", "warehouse"]),
        ("front-desk-escalation-fanout", "Front Desk Escalation Fan-Out", ["ehr", "slack", "email"]),
        ("new-patient-form-processor", "New Patient Form Processor", ["ehr", "email"]),
        ("document-checklist-reminder", "Document Checklist Reminder", ["ehr", "email"]),
        ("billing-question-escalation", "Billing Question Escalation", ["billing", "slack"]),
        ("daily-no-show-summary", "Daily No-Show Summary", ["scheduling", "email"]),
        ("duplicate-patient-record-sweep", "Duplicate Patient Record Sweep", ["ehr"]),
        ("payer-eligibility-lookup", "Payer Eligibility Lookup", ["billing"]),
        ("intake-priority-auto-tagger", "Intake Priority Auto-Tagger", ["ehr"]),
        ("response-time-breach-alert", "Response Time Breach Alert", ["ehr", "slack"]),
        ("inactive-patient-record-archival", "Inactive Patient Record Archival", ["ehr"]),
        ("new-patient-onboarding-trigger", "New Patient Onboarding Trigger", ["ehr", "email"]),
        ("intake-survey-response-router", "Intake Survey Response Router", ["survey", "ehr"]),
        ("appointment-change-broadcast", "Appointment Change Broadcast", ["scheduling", "slack"]),
        ("ehr-integration-health-probe", "EHR Integration Health Probe", ["ehr"]),
    ],
    "homecare-admin": [
        ("caregiver-shift-intake-router", "Caregiver Shift Intake Router", ["scheduling", "slack"]),
        ("visit-status-change-notifier", "Visit Status Change Notifier", ["scheduling", "email"]),
        ("weekly-staffing-digest", "Weekly Staffing Digest", ["scheduling", "email"]),
        ("missed-evv-clock-in-monitor", "Missed EVV Clock-In Monitor", ["evv", "slack"]),
        ("family-followup-reminder", "Family Follow-Up Reminder", ["crm", "email"]),
        ("shift-records-sync-to-spreadsheet", "Shift Records Sync To Spreadsheet", ["scheduling", "sheets"]),
        ("escalation-fanout-to-on-call", "Escalation Fan-Out To On-Call", ["scheduling", "slack", "email"]),
        ("referral-intake-form-processor", "Referral Intake Form Processor", ["crm", "email"]),
        ("compliance-document-checklist", "Compliance Document Checklist", ["docs", "email"]),
        ("complaint-escalation", "Complaint Escalation", ["crm", "slack"]),
        ("daily-coverage-summary", "Daily Coverage Summary", ["scheduling", "email"]),
        ("duplicate-client-record-sweep", "Duplicate Client Record Sweep", ["crm"]),
        ("caregiver-credential-lookup", "Caregiver Credential Lookup", ["hr"]),
        ("visit-priority-auto-tagger", "Visit Priority Auto-Tagger", ["scheduling"]),
        ("evv-late-clock-in-alert", "EVV Late Clock-In Alert", ["evv", "slack"]),
        ("inactive-client-archival", "Inactive Client Archival", ["crm"]),
        ("new-client-onboarding-trigger", "New Client Onboarding Trigger", ["crm", "email"]),
        ("family-faq-routing", "Family FAQ Routing", ["helpdesk"]),
        ("shift-change-broadcast", "Shift Change Broadcast", ["scheduling", "slack"]),
        ("scheduling-integration-health-probe", "Scheduling Integration Health Probe", ["scheduling"]),
    ],
    "hr-recruiting": [
        ("applicant-intake-router", "Applicant Intake Router", ["ats", "slack"]),
        ("interview-stage-change-notifier", "Interview Stage Change Notifier", ["ats", "email"]),
        ("weekly-pipeline-digest", "Weekly Pipeline Digest", ["ats", "email"]),
        ("stalled-candidate-monitor", "Stalled Candidate Monitor", ["ats", "slack"]),
        ("post-interview-followup", "Post-Interview Follow-Up", ["ats", "email"]),
        ("candidate-sync-to-spreadsheet", "Candidate Sync To Spreadsheet", ["ats", "sheets"]),
        ("offer-approval-fanout", "Offer Approval Fan-Out", ["ats", "slack", "email"]),
        ("careers-form-processor", "Careers Form Processor", ["ats", "email"]),
        ("onboarding-document-checklist", "Onboarding Document Checklist", ["hris", "email"]),
        ("background-check-escalation", "Background Check Escalation", ["bgc", "slack"]),
        ("daily-recruiter-rollup", "Daily Recruiter Rollup", ["ats", "email"]),
        ("duplicate-candidate-sweep", "Duplicate Candidate Sweep", ["ats"]),
        ("resume-skills-enrichment", "Resume Skills Enrichment", ["ats", "enrichment"]),
        ("candidate-stage-auto-tagger", "Candidate Stage Auto-Tagger", ["ats"]),
        ("time-to-hire-breach-alert", "Time-To-Hire Breach Alert", ["ats", "slack"]),
        ("inactive-candidate-archival", "Inactive Candidate Archival", ["ats"]),
        ("new-hire-onboarding-trigger", "New Hire Onboarding Trigger", ["hris", "email"]),
        ("exit-interview-response-router", "Exit Interview Response Router", ["survey", "hris"]),
        ("offer-letter-broadcast", "Offer Letter Broadcast", ["ats", "slack"]),
        ("ats-integration-health-probe", "ATS Integration Health Probe", ["ats"]),
    ],
    "finance-admin": [
        ("invoice-intake-router", "Invoice Intake Router", ["accounting", "slack"]),
        ("invoice-status-change-notifier", "Invoice Status Change Notifier", ["accounting", "email"]),
        ("weekly-finance-digest", "Weekly Finance Digest", ["accounting", "email"]),
        ("overdue-invoice-monitor", "Overdue Invoice Monitor", ["accounting", "slack"]),
        ("payment-reminder-followup", "Payment Reminder Follow-Up", ["accounting", "email"]),
        ("transactions-sync-to-warehouse", "Transactions Sync To Warehouse", ["accounting", "warehouse"]),
        ("expense-approval-fanout", "Expense Approval Fan-Out", ["expenses", "slack", "email"]),
        ("vendor-form-processor", "Vendor Form Processor", ["accounting", "email"]),
        ("month-end-close-checklist", "Month-End Close Checklist", ["accounting", "email"]),
        ("budget-variance-escalation", "Budget Variance Escalation", ["accounting", "slack"]),
        ("daily-cashflow-summary", "Daily Cashflow Summary", ["accounting", "email"]),
        ("duplicate-vendor-sweep", "Duplicate Vendor Sweep", ["accounting"]),
        ("vendor-enrichment-lookup", "Vendor Enrichment Lookup", ["accounting", "enrichment"]),
        ("expense-category-auto-tagger", "Expense Category Auto-Tagger", ["expenses"]),
        ("ap-aging-breach-alert", "AP Aging Breach Alert", ["accounting", "slack"]),
        ("closed-account-archival", "Closed Account Archival", ["accounting"]),
        ("new-vendor-onboarding-trigger", "New Vendor Onboarding Trigger", ["accounting", "email"]),
        ("audit-survey-response-router", "Audit Survey Response Router", ["survey", "accounting"]),
        ("approval-decision-broadcast", "Approval Decision Broadcast", ["accounting", "slack"]),
        ("accounting-integration-health-probe", "Accounting Integration Health Probe", ["accounting"]),
    ],
    "legal-admin": [
        ("matter-intake-router", "Matter Intake Router", ["matter-mgmt", "slack"]),
        ("matter-status-change-notifier", "Matter Status Change Notifier", ["matter-mgmt", "email"]),
        ("weekly-matter-digest", "Weekly Matter Digest", ["matter-mgmt", "email"]),
        ("stalled-matter-monitor", "Stalled Matter Monitor", ["matter-mgmt", "slack"]),
        ("court-deadline-reminder", "Court Deadline Reminder", ["calendar", "email"]),
        ("contract-sync-to-spreadsheet", "Contract Sync To Spreadsheet", ["clm", "sheets"]),
        ("conflict-check-fanout", "Conflict Check Fan-Out", ["matter-mgmt", "slack", "email"]),
        ("client-intake-form-processor", "Client Intake Form Processor", ["matter-mgmt", "email"]),
        ("compliance-document-checklist", "Compliance Document Checklist", ["docs", "email"]),
        ("nda-breach-escalation", "NDA Breach Escalation", ["matter-mgmt", "slack"]),
        ("daily-billable-hours-rollup", "Daily Billable Hours Rollup", ["timekeeping", "email"]),
        ("duplicate-matter-sweep", "Duplicate Matter Sweep", ["matter-mgmt"]),
        ("counterparty-enrichment-lookup", "Counterparty Enrichment Lookup", ["clm", "enrichment"]),
        ("matter-area-auto-tagger", "Matter Area Auto-Tagger", ["matter-mgmt"]),
        ("filing-sla-breach-alert", "Filing SLA Breach Alert", ["matter-mgmt", "slack"]),
        ("closed-matter-archival", "Closed Matter Archival", ["matter-mgmt"]),
        ("new-client-onboarding-trigger", "New Client Onboarding Trigger", ["matter-mgmt", "email"]),
        ("client-feedback-response-router", "Client Feedback Response Router", ["survey", "matter-mgmt"]),
        ("filing-completion-broadcast", "Filing Completion Broadcast", ["matter-mgmt", "slack"]),
        ("matter-mgmt-integration-health-probe", "Matter Management Integration Health Probe", ["matter-mgmt"]),
    ],
    "education": [
        ("enrollment-intake-router", "Enrollment Intake Router", ["sis", "slack"]),
        ("enrollment-status-change-notifier", "Enrollment Status Change Notifier", ["sis", "email"]),
        ("weekly-academic-digest", "Weekly Academic Digest", ["lms", "email"]),
        ("at-risk-student-monitor", "At-Risk Student Monitor", ["sis", "slack"]),
        ("assignment-reminder-followup", "Assignment Reminder Follow-Up", ["lms", "email"]),
        ("course-roster-sync-to-spreadsheet", "Course Roster Sync To Spreadsheet", ["sis", "sheets"]),
        ("parent-update-fanout", "Parent Update Fan-Out", ["sis", "email", "sms"]),
        ("course-registration-form-processor", "Course Registration Form Processor", ["sis", "email"]),
        ("onboarding-document-checklist", "Onboarding Document Checklist", ["sis", "email"]),
        ("misconduct-escalation", "Misconduct Escalation", ["sis", "slack"]),
        ("daily-attendance-summary", "Daily Attendance Summary", ["sis", "email"]),
        ("duplicate-student-record-sweep", "Duplicate Student Record Sweep", ["sis"]),
        ("transcript-enrichment-lookup", "Transcript Enrichment Lookup", ["sis"]),
        ("course-track-auto-tagger", "Course Track Auto-Tagger", ["lms"]),
        ("grade-submission-breach-alert", "Grade Submission Breach Alert", ["lms", "slack"]),
        ("inactive-account-archival", "Inactive Account Archival", ["lms"]),
        ("new-student-onboarding-trigger", "New Student Onboarding Trigger", ["sis", "email"]),
        ("course-survey-response-router", "Course Survey Response Router", ["survey", "lms"]),
        ("schedule-change-broadcast", "Schedule Change Broadcast", ["sis", "email"]),
        ("lms-integration-health-probe", "LMS Integration Health Probe", ["lms"]),
    ],
    "real-estate": [
        ("lead-intake-router", "Lead Intake Router", ["crm", "slack"]),
        ("listing-status-change-notifier", "Listing Status Change Notifier", ["mls", "email"]),
        ("weekly-listings-digest", "Weekly Listings Digest", ["mls", "email"]),
        ("price-change-monitor", "Price Change Monitor", ["mls", "slack"]),
        ("showing-reminder-followup", "Showing Reminder Follow-Up", ["calendar", "email"]),
        ("listings-sync-to-spreadsheet", "Listings Sync To Spreadsheet", ["mls", "sheets"]),
        ("offer-update-fanout", "Offer Update Fan-Out", ["crm", "email", "slack"]),
        ("showing-request-form-processor", "Showing Request Form Processor", ["crm", "calendar"]),
        ("closing-document-checklist", "Closing Document Checklist", ["docs", "email"]),
        ("inspection-issue-escalation", "Inspection Issue Escalation", ["crm", "slack"]),
        ("daily-pipeline-summary", "Daily Pipeline Summary", ["crm", "email"]),
        ("duplicate-listing-sweep", "Duplicate Listing Sweep", ["mls"]),
        ("property-enrichment-lookup", "Property Enrichment Lookup", ["mls", "enrichment"]),
        ("listing-type-auto-tagger", "Listing Type Auto-Tagger", ["mls"]),
        ("offer-response-sla-alert", "Offer Response SLA Alert", ["crm", "slack"]),
        ("expired-listing-archival", "Expired Listing Archival", ["mls"]),
        ("new-client-onboarding-trigger", "New Client Onboarding Trigger", ["crm", "email"]),
        ("buyer-survey-response-router", "Buyer Survey Response Router", ["survey", "crm"]),
        ("open-house-broadcast", "Open House Broadcast", ["mls", "esp"]),
        ("mls-integration-health-probe", "MLS Integration Health Probe", ["mls"]),
    ],
    "saas-ops": [
        ("trial-signup-intake-router", "Trial Signup Intake Router", ["crm", "slack"]),
        ("plan-change-notifier", "Plan Change Notifier", ["billing", "email"]),
        ("weekly-usage-digest", "Weekly Usage Digest", ["analytics", "email"]),
        ("low-engagement-monitor", "Low Engagement Monitor", ["analytics", "slack"]),
        ("trial-end-reminder", "Trial End Reminder", ["crm", "email"]),
        ("accounts-sync-to-warehouse", "Accounts Sync To Warehouse", ["app-db", "warehouse"]),
        ("seat-overage-fanout", "Seat Overage Fan-Out", ["billing", "slack", "email"]),
        ("contact-sales-form-processor", "Contact Sales Form Processor", ["crm", "email"]),
        ("provisioning-checklist-reminder", "Provisioning Checklist Reminder", ["provisioning", "slack"]),
        ("incident-escalation", "Incident Escalation", ["paging", "slack"]),
        ("daily-churn-risk-rollup", "Daily Churn Risk Rollup", ["analytics", "email"]),
        ("duplicate-workspace-sweep", "Duplicate Workspace Sweep", ["app-db"]),
        ("account-enrichment-on-signup", "Account Enrichment On Signup", ["crm", "enrichment"]),
        ("feature-flag-auto-tagger", "Feature Flag Auto-Tagger", ["feature-flags"]),
        ("api-latency-breach-alert", "API Latency Breach Alert", ["observability", "slack"]),
        ("cancelled-account-archival", "Cancelled Account Archival", ["app-db"]),
        ("new-workspace-onboarding-trigger", "New Workspace Onboarding Trigger", ["app-db", "email"]),
        ("nps-survey-response-router", "NPS Survey Response Router", ["survey", "crm"]),
        ("release-notes-broadcast", "Release Notes Broadcast", ["docs", "slack", "email"]),
        ("app-integration-health-probe", "App Integration Health Probe", ["app-db"]),
    ],
    "devops": [
        ("ci-failure-intake-router", "CI Failure Intake Router", ["ci", "slack"]),
        ("deploy-status-change-notifier", "Deploy Status Change Notifier", ["ci", "slack"]),
        ("weekly-deploy-digest", "Weekly Deploy Digest", ["ci", "email"]),
        ("flaky-test-monitor", "Flaky Test Monitor", ["ci", "slack"]),
        ("stale-branch-reminder", "Stale Branch Reminder", ["git", "email"]),
        ("artifact-sync-to-storage", "Artifact Sync To Storage", ["ci", "storage"]),
        ("incident-page-fanout", "Incident Page Fan-Out", ["paging", "slack", "email"]),
        ("deploy-request-form-processor", "Deploy Request Form Processor", ["ci", "slack"]),
        ("release-readiness-checklist", "Release Readiness Checklist", ["ci", "slack"]),
        ("on-call-escalation", "On-Call Escalation", ["paging", "slack"]),
        ("daily-build-summary", "Daily Build Summary", ["ci", "email"]),
        ("duplicate-pipeline-sweep", "Duplicate Pipeline Sweep", ["ci"]),
        ("commit-author-enrichment", "Commit Author Enrichment", ["git"]),
        ("pipeline-stage-auto-tagger", "Pipeline Stage Auto-Tagger", ["ci"]),
        ("deploy-frequency-breach-alert", "Deploy Frequency Breach Alert", ["ci", "slack"]),
        ("retired-pipeline-archival", "Retired Pipeline Archival", ["ci"]),
        ("new-repo-onboarding-trigger", "New Repo Onboarding Trigger", ["git", "ci"]),
        ("postmortem-survey-response-router", "Postmortem Survey Response Router", ["survey", "docs"]),
        ("release-broadcast", "Release Broadcast", ["ci", "slack", "email"]),
        ("ci-integration-health-probe", "CI Integration Health Probe", ["ci"]),
    ],
    "data-engineering": [
        ("pipeline-failure-intake-router", "Pipeline Failure Intake Router", ["orchestrator", "slack"]),
        ("dataset-update-notifier", "Dataset Update Notifier", ["warehouse", "slack"]),
        ("weekly-pipeline-digest", "Weekly Pipeline Digest", ["orchestrator", "email"]),
        ("stale-dataset-monitor", "Stale Dataset Monitor", ["warehouse", "slack"]),
        ("backfill-reminder", "Backfill Reminder", ["orchestrator", "email"]),
        ("metrics-sync-to-warehouse", "Metrics Sync To Warehouse", ["app-db", "warehouse"]),
        ("schema-change-fanout", "Schema Change Fan-Out", ["warehouse", "slack", "email"]),
        ("data-request-form-processor", "Data Request Form Processor", ["ticketing", "email"]),
        ("data-quality-checklist", "Data Quality Checklist", ["orchestrator", "slack"]),
        ("data-incident-escalation", "Data Incident Escalation", ["paging", "slack"]),
        ("daily-row-count-summary", "Daily Row Count Summary", ["warehouse", "email"]),
        ("duplicate-row-sweep", "Duplicate Row Sweep", ["warehouse"]),
        ("dimension-enrichment-lookup", "Dimension Enrichment Lookup", ["warehouse", "enrichment"]),
        ("dataset-owner-auto-tagger", "Dataset Owner Auto-Tagger", ["warehouse"]),
        ("sla-freshness-breach-alert", "SLA Freshness Breach Alert", ["warehouse", "slack"]),
        ("deprecated-dataset-archival", "Deprecated Dataset Archival", ["warehouse"]),
        ("new-source-onboarding-trigger", "New Source Onboarding Trigger", ["orchestrator", "warehouse"]),
        ("data-trust-survey-router", "Data Trust Survey Router", ["survey", "warehouse"]),
        ("dataset-release-broadcast", "Dataset Release Broadcast", ["warehouse", "slack"]),
        ("warehouse-integration-health-probe", "Warehouse Integration Health Probe", ["warehouse"]),
    ],
    "content-social": [
        ("content-idea-intake-router", "Content Idea Intake Router", ["cms", "slack"]),
        ("post-status-change-notifier", "Post Status Change Notifier", ["cms", "slack"]),
        ("weekly-content-digest", "Weekly Content Digest", ["cms", "email"]),
        ("low-engagement-post-monitor", "Low Engagement Post Monitor", ["analytics", "slack"]),
        ("draft-review-reminder", "Draft Review Reminder", ["cms", "email"]),
        ("posts-sync-to-spreadsheet", "Posts Sync To Spreadsheet", ["cms", "sheets"]),
        ("multi-platform-publish-fanout", "Multi-Platform Publish Fan-Out", ["cms", "social"]),
        ("guest-post-form-processor", "Guest Post Form Processor", ["cms", "email"]),
        ("publishing-checklist-reminder", "Publishing Checklist Reminder", ["cms", "slack"]),
        ("comment-moderation-escalation", "Comment Moderation Escalation", ["cms", "slack"]),
        ("daily-content-rollup", "Daily Content Rollup", ["cms", "email"]),
        ("duplicate-post-sweep", "Duplicate Post Sweep", ["cms"]),
        ("topic-enrichment-lookup", "Topic Enrichment Lookup", ["cms"]),
        ("post-topic-auto-tagger", "Post Topic Auto-Tagger", ["cms"]),
        ("publish-sla-breach-alert", "Publish SLA Breach Alert", ["cms", "slack"]),
        ("archived-post-cleanup", "Archived Post Cleanup", ["cms"]),
        ("new-contributor-onboarding-trigger", "New Contributor Onboarding Trigger", ["cms", "email"]),
        ("reader-survey-response-router", "Reader Survey Response Router", ["survey", "cms"]),
        ("scheduled-post-broadcast", "Scheduled Post Broadcast", ["cms", "social"]),
        ("cms-integration-health-probe", "CMS Integration Health Probe", ["cms"]),
    ],
    "it-ops-security": [
        ("ticket-intake-router", "IT Ticket Intake Router", ["itsm", "slack"]),
        ("incident-status-notifier", "Incident Status Notifier", ["paging", "slack"]),
        ("weekly-security-digest", "Weekly Security Digest", ["siem", "email"]),
        ("failed-login-monitor", "Failed Login Monitor", ["siem", "slack"]),
        ("patch-window-reminder", "Patch Window Reminder", ["itsm", "email"]),
        ("asset-sync-to-cmdb", "Asset Sync To CMDB", ["mdm", "cmdb"]),
        ("phishing-report-fanout", "Phishing Report Fan-Out", ["email", "slack", "siem"]),
        ("access-request-form-processor", "Access Request Form Processor", ["iam", "ticketing"]),
        ("offboarding-checklist-reminder", "Offboarding Checklist Reminder", ["iam", "email"]),
        ("severity-1-escalation", "Severity-1 Escalation", ["paging", "slack"]),
        ("daily-vuln-summary", "Daily Vulnerability Summary", ["vuln-scanner", "email"]),
        ("duplicate-asset-sweep", "Duplicate Asset Sweep", ["cmdb"]),
        ("ip-reputation-enrichment", "IP Reputation Enrichment", ["threat-intel"]),
        ("incident-severity-auto-tagger", "Incident Severity Auto-Tagger", ["itsm"]),
        ("mttr-breach-alert", "MTTR Breach Alert", ["itsm", "slack"]),
        ("decommissioned-asset-archival", "Decommissioned Asset Archival", ["cmdb"]),
        ("new-employee-access-trigger", "New Employee Access Trigger", ["iam", "email"]),
        ("phishing-test-survey-router", "Phishing Test Survey Router", ["survey", "siem"]),
        ("maintenance-window-broadcast", "Maintenance Window Broadcast", ["itsm", "slack"]),
        ("siem-integration-health-probe", "SIEM Integration Health Probe", ["siem"]),
    ],
    "project-management": [
        ("task-intake-router", "Task Intake Router", ["project-tracker", "slack"]),
        ("status-change-notifier", "Status Change Notifier", ["project-tracker", "slack"]),
        ("weekly-status-digest", "Weekly Status Digest", ["project-tracker", "email"]),
        ("blocked-task-monitor", "Blocked Task Monitor", ["project-tracker", "slack"]),
        ("upcoming-due-date-reminder", "Upcoming Due Date Reminder", ["project-tracker", "email"]),
        ("tasks-sync-to-spreadsheet", "Tasks Sync To Spreadsheet", ["project-tracker", "sheets"]),
        ("milestone-completion-fanout", "Milestone Completion Fan-Out", ["project-tracker", "slack", "email"]),
        ("request-form-processor", "Request Form Processor", ["project-tracker", "email"]),
        ("kickoff-checklist-reminder", "Kickoff Checklist Reminder", ["project-tracker", "email"]),
        ("blocker-escalation", "Blocker Escalation", ["project-tracker", "slack"]),
        ("daily-standup-rollup", "Daily Standup Rollup", ["project-tracker", "slack"]),
        ("duplicate-task-sweep", "Duplicate Task Sweep", ["project-tracker"]),
        ("assignee-enrichment-lookup", "Assignee Enrichment Lookup", ["hris"]),
        ("project-area-auto-tagger", "Project Area Auto-Tagger", ["project-tracker"]),
        ("milestone-sla-breach-alert", "Milestone SLA Breach Alert", ["project-tracker", "slack"]),
        ("archived-project-cleanup", "Archived Project Cleanup", ["project-tracker"]),
        ("new-project-onboarding-trigger", "New Project Onboarding Trigger", ["project-tracker", "email"]),
        ("retrospective-survey-router", "Retrospective Survey Router", ["survey", "project-tracker"]),
        ("status-update-broadcast", "Status Update Broadcast", ["project-tracker", "slack"]),
        ("project-tracker-integration-health-probe", "Project Tracker Integration Health Probe", ["project-tracker"]),
    ],
    "customer-success": [
        ("new-account-intake-router", "New Account Intake Router", ["crm", "slack"]),
        ("health-score-change-notifier", "Health Score Change Notifier", ["cs-platform", "slack"]),
        ("weekly-account-digest", "Weekly Account Digest", ["cs-platform", "email"]),
        ("low-activity-monitor", "Low Activity Monitor", ["cs-platform", "slack"]),
        ("renewal-followup-reminder", "Renewal Follow-Up Reminder", ["cs-platform", "email"]),
        ("accounts-sync-to-warehouse", "Accounts Sync To Warehouse", ["cs-platform", "warehouse"]),
        ("expansion-opportunity-fanout", "Expansion Opportunity Fan-Out", ["cs-platform", "slack", "email"]),
        ("feedback-form-processor", "Feedback Form Processor", ["cs-platform", "email"]),
        ("onboarding-checklist-reminder", "Onboarding Checklist Reminder", ["cs-platform", "email"]),
        ("at-risk-escalation", "At-Risk Escalation", ["cs-platform", "slack"]),
        ("daily-csm-rollup", "Daily CSM Rollup", ["cs-platform", "email"]),
        ("duplicate-account-sweep", "Duplicate Account Sweep", ["cs-platform"]),
        ("account-enrichment-lookup", "Account Enrichment Lookup", ["cs-platform", "enrichment"]),
        ("segment-auto-tagger", "Segment Auto-Tagger", ["cs-platform"]),
        ("renewal-sla-breach-alert", "Renewal SLA Breach Alert", ["cs-platform", "slack"]),
        ("churned-account-archival", "Churned Account Archival", ["cs-platform"]),
        ("new-customer-onboarding-trigger", "New Customer Onboarding Trigger", ["cs-platform", "email"]),
        ("qbr-survey-response-router", "QBR Survey Response Router", ["survey", "cs-platform"]),
        ("product-update-broadcast", "Product Update Broadcast", ["cs-platform", "email"]),
        ("cs-platform-integration-health-probe", "CS Platform Integration Health Probe", ["cs-platform"]),
    ],
    "logistics-operations": [
        ("shipment-intake-router", "Shipment Intake Router", ["wms", "slack"]),
        ("shipment-status-change-notifier", "Shipment Status Change Notifier", ["wms", "email"]),
        ("weekly-operations-digest", "Weekly Operations Digest", ["wms", "email"]),
        ("delayed-shipment-monitor", "Delayed Shipment Monitor", ["wms", "slack"]),
        ("pickup-reminder", "Pickup Reminder", ["wms", "sms"]),
        ("inventory-sync-to-spreadsheet", "Inventory Sync To Spreadsheet", ["wms", "sheets"]),
        ("delivery-exception-fanout", "Delivery Exception Fan-Out", ["wms", "slack", "email"]),
        ("carrier-form-processor", "Carrier Form Processor", ["wms", "email"]),
        ("loading-checklist-reminder", "Loading Checklist Reminder", ["wms", "slack"]),
        ("damaged-goods-escalation", "Damaged Goods Escalation", ["wms", "slack"]),
        ("daily-shipping-rollup", "Daily Shipping Rollup", ["wms", "email"]),
        ("duplicate-shipment-sweep", "Duplicate Shipment Sweep", ["wms"]),
        ("address-validation-enrichment", "Address Validation Enrichment", ["validation"]),
        ("carrier-auto-tagger", "Carrier Auto-Tagger", ["wms"]),
        ("delivery-sla-breach-alert", "Delivery SLA Breach Alert", ["wms", "slack"]),
        ("inactive-route-archival", "Inactive Route Archival", ["wms"]),
        ("new-warehouse-onboarding-trigger", "New Warehouse Onboarding Trigger", ["wms", "email"]),
        ("carrier-survey-response-router", "Carrier Survey Response Router", ["survey", "wms"]),
        ("route-change-broadcast", "Route Change Broadcast", ["wms", "slack"]),
        ("wms-integration-health-probe", "WMS Integration Health Probe", ["wms"]),
    ],
    "internal-tools": [
        ("internal-request-intake-router", "Internal Request Intake Router", ["ticketing", "slack"]),
        ("request-status-change-notifier", "Request Status Change Notifier", ["ticketing", "slack"]),
        ("weekly-internal-digest", "Weekly Internal Digest", ["ticketing", "email"]),
        ("stalled-request-monitor", "Stalled Request Monitor", ["ticketing", "slack"]),
        ("policy-acknowledgement-reminder", "Policy Acknowledgement Reminder", ["intranet", "email"]),
        ("approvals-sync-to-spreadsheet", "Approvals Sync To Spreadsheet", ["ticketing", "sheets"]),
        ("announcement-fanout", "Announcement Fan-Out", ["intranet", "slack", "email"]),
        ("supply-request-form-processor", "Supply Request Form Processor", ["ticketing", "email"]),
        ("hardware-checklist-reminder", "Hardware Checklist Reminder", ["ticketing", "email"]),
        ("urgent-internal-escalation", "Urgent Internal Escalation", ["ticketing", "slack"]),
        ("daily-internal-rollup", "Daily Internal Rollup", ["ticketing", "email"]),
        ("duplicate-request-sweep", "Duplicate Request Sweep", ["ticketing"]),
        ("requester-enrichment-lookup", "Requester Enrichment Lookup", ["hris"]),
        ("request-type-auto-tagger", "Request Type Auto-Tagger", ["ticketing"]),
        ("approval-sla-breach-alert", "Approval SLA Breach Alert", ["ticketing", "slack"]),
        ("closed-request-archival", "Closed Request Archival", ["ticketing"]),
        ("new-employee-tools-trigger", "New Employee Tools Trigger", ["iam", "ticketing"]),
        ("employee-survey-response-router", "Employee Survey Response Router", ["survey", "hris"]),
        ("policy-update-broadcast", "Policy Update Broadcast", ["intranet", "email"]),
        ("ticketing-integration-health-probe", "Ticketing Integration Health Probe", ["ticketing"]),
    ],
    "ai-agents": [
        ("inbound-query-intake-router", "Inbound Query Intake Router", ["llm-service", "slack"]),
        ("answer-quality-change-notifier", "Answer Quality Change Notifier", ["llm-service", "slack"]),
        ("weekly-usage-digest", "Weekly Usage Digest", ["llm-service", "email"]),
        ("low-confidence-answer-monitor", "Low Confidence Answer Monitor", ["llm-service", "slack"]),
        ("follow-up-question-reminder", "Follow-Up Question Reminder", ["llm-service", "email"]),
        ("conversations-sync-to-warehouse", "Conversations Sync To Warehouse", ["llm-service", "warehouse"]),
        ("escalation-to-human-fanout", "Escalation To Human Fan-Out", ["llm-service", "slack", "email"]),
        ("prompt-feedback-form-processor", "Prompt Feedback Form Processor", ["llm-service", "warehouse"]),
        ("guardrail-checklist-reminder", "Guardrail Checklist Reminder", ["llm-service"]),
        ("policy-violation-escalation", "Policy Violation Escalation", ["llm-service", "slack"]),
        ("daily-agent-rollup", "Daily Agent Rollup", ["llm-service", "email"]),
        ("duplicate-conversation-sweep", "Duplicate Conversation Sweep", ["llm-service"]),
        ("user-context-enrichment-lookup", "User Context Enrichment Lookup", ["crm"]),
        ("intent-auto-tagger", "Intent Auto-Tagger", ["llm-service"]),
        ("latency-breach-alert", "Latency Breach Alert", ["llm-service", "slack"]),
        ("stale-conversation-archival", "Stale Conversation Archival", ["llm-service"]),
        ("new-agent-onboarding-trigger", "New Agent Onboarding Trigger", ["llm-service", "docs"]),
        ("rating-survey-response-router", "Rating Survey Response Router", ["survey", "llm-service"]),
        ("model-update-broadcast", "Model Update Broadcast", ["llm-service", "slack"]),
        ("llm-service-integration-health-probe", "LLM Service Integration Health Probe", ["llm-service"]),
    ],
}


CATEGORY_DESCRIPTIONS = {
    "sales": "sales operations",
    "marketing": "marketing operations",
    "customer-support": "customer support operations",
    "ecommerce": "ecommerce operations",
    "healthcare-admin": "healthcare administration",
    "homecare-admin": "homecare administration",
    "hr-recruiting": "HR and recruiting operations",
    "finance-admin": "finance administration",
    "legal-admin": "legal administration",
    "education": "education administration",
    "real-estate": "real estate operations",
    "saas-ops": "SaaS operations",
    "devops": "DevOps and release operations",
    "data-engineering": "data engineering operations",
    "content-social": "content and social operations",
    "it-ops-security": "IT operations and security",
    "project-management": "project management operations",
    "customer-success": "customer success operations",
    "logistics-operations": "logistics and warehouse operations",
    "internal-tools": "internal tooling operations",
    "ai-agents": "AI agent operations",
}


# ---------------------------------------------------------------------------
# Assemblers
# ---------------------------------------------------------------------------


def build_workflow_files(
    category: str,
    topic_index: int,
    topic: tuple[str, str, list[str]],
) -> dict[str, Any]:
    slug_part, base_title, declared_integrations = topic
    pattern_name, builder = PATTERN_BUILDERS[topic_index % len(PATTERN_BUILDERS)]
    slug = f"{category}-{slug_part}"
    title = base_title
    label = title

    built = builder(slug, label)
    nodes = built["nodes"]
    edges = built["edges"]
    ir_steps = built["ir_steps"]
    trigger_kind = built["trigger_kind"]
    has_webhook = built["has_webhook"]
    has_code = built["has_code"]
    summary_lines = built["summary"]

    workflow_name = f"{title} (Template)"

    # n8n workflow object
    workflow_json = {
        "name": workflow_name,
        "nodes": nodes,
        "connections": build_connections(edges),
        "settings": {"executionOrder": "v1"},
        "active": False,
        "tags": [
            {"name": f"category:{category}"},
            {"name": f"pattern:{pattern_name}"},
            {"name": "expansion-pack-v0"},
        ],
        "meta": {
            "templateGenerator": "open-workflow-library-expansion-pack-v0",
            "templateCategory": category,
            "templatePattern": pattern_name,
        },
        "versionId": det_uuid(slug, "version"),
        "id": det_uuid(slug, "workflow"),
    }

    # Determine risk level
    if has_code and has_webhook:
        risk_level = "high"
    elif has_code or has_webhook:
        risk_level = "medium"
    else:
        risk_level = "low"

    purpose = (
        f"{title}: a reusable {CATEGORY_DESCRIPTIONS[category]} template that "
        f"{summary_lines[0].lower()} and {summary_lines[-1].lower()}."
    )

    integrations = sorted(set(declared_integrations + ["http"]))
    if has_code:
        integrations = sorted(set(integrations + ["inline-code"]))
    if has_webhook:
        integrations = sorted(set(integrations + ["webhook"]))

    # IR object
    workflow_id = det_uuid(slug, "ir")
    ir = {
        "id": workflow_id,
        "name": workflow_name,
        "description": purpose,
        "frameworkSource": "generated",
        "goal": summary_lines[0],
        "trigger": {"kind": trigger_kind, "config": {}},
        "steps": ir_steps,
        "integrations": integrations,
        "credentialsRequired": [
            {
                "name": "generic_http_credentials",
                "kind": "apiKey",
                "service": integ,
            }
            for integ in declared_integrations
        ],
        "inputs": [
            {
                "name": "payload",
                "type": "object",
                "required": True,
                "description": "Workflow input payload. Shape depends on trigger and pattern.",
            }
        ],
        "outputs": [
            {
                "name": "result",
                "type": "object",
                "description": "Final status object produced by the workflow.",
            }
        ],
        "risks": [
            f"risk-level:{risk_level}",
            "uses-placeholder-credentials",
            "not-production-tested",
        ],
        "tags": [
            f"category:{category}",
            f"pattern:{pattern_name}",
            "expansion-pack-v0",
            "generated",
        ],
        "sourceWorkflowPath": (
            f"workflows/generated/{PACK_NAME}/{category}/{slug}/workflow.json"
        ),
        "generationStatus": "generated",
        "validationStatus": "unvalidated",
        "createdAt": GEN_TIMESTAMP,
        "updatedAt": GEN_TIMESTAMP,
    }

    # README
    readme = build_readme(
        category=category,
        slug=slug,
        title=title,
        purpose=purpose,
        trigger_kind=trigger_kind,
        summary_lines=summary_lines,
        declared_integrations=declared_integrations,
        risk_level=risk_level,
        has_code=has_code,
        has_webhook=has_webhook,
        pattern_name=pattern_name,
    )

    catalog_entry = {
        "id": workflow_id,
        "title": workflow_name,
        "description": purpose,
        "framework": "n8n",
        "category": category,
        "useCase": title,
        "integrations": integrations,
        "triggerType": trigger_kind,
        "credentialsRequired": [c["service"] for c in ir["credentialsRequired"]],
        "hasCodeNode": has_code,
        "hasWebhook": has_webhook,
        "riskLevel": risk_level,
        "status": "indexed",
        "sourcePath": ir["sourceWorkflowPath"],
        "testedWith": [],
        "notes": (
            "Generated template. Not production-tested. "
            "Configure credentials and review before importing."
        ),
    }

    return {
        "slug": slug,
        "workflow_json": workflow_json,
        "ir_json": ir,
        "readme": readme,
        "catalog_entry": catalog_entry,
        "pattern_name": pattern_name,
        "risk_level": risk_level,
    }


def build_readme(
    category: str,
    slug: str,
    title: str,
    purpose: str,
    trigger_kind: str,
    summary_lines: list[str],
    declared_integrations: list[str],
    risk_level: str,
    has_code: bool,
    has_webhook: bool,
    pattern_name: str,
) -> str:
    lines: list[str] = []
    lines.append(f"# {title} (Template)")
    lines.append("")
    lines.append(f"**Category:** `{category}`  ")
    lines.append(f"**Pattern:** `{pattern_name}`  ")
    lines.append(f"**Trigger:** `{trigger_kind}`  ")
    lines.append(f"**Risk level:** `{risk_level}`  ")
    lines.append(f"**Slug:** `{slug}`")
    lines.append("")
    lines.append("## Purpose")
    lines.append("")
    lines.append(purpose)
    lines.append("")
    lines.append("## Steps overview")
    lines.append("")
    for s in summary_lines:
        lines.append(f"- {s}")
    lines.append("")
    lines.append("## Required integrations")
    lines.append("")
    if declared_integrations:
        for integ in declared_integrations:
            lines.append(f"- `{integ}`")
    else:
        lines.append("- None declared beyond generic HTTP.")
    lines.append("")
    lines.append("## Credentials to configure")
    lines.append("")
    lines.append(
        "All credential fields use placeholder tokens. Replace before importing:"
    )
    lines.append("")
    for p in sorted(set(PLACEHOLDERS.values())):
        lines.append(f"- `{p}`")
    lines.append("")
    lines.append("## Setup notes")
    lines.append("")
    lines.append("- Import `workflow.json` into n8n; do not enable until reviewed.")
    lines.append("- Replace all placeholder URLs (`https://api.example.com/...`) with your real endpoints.")
    lines.append("- Replace all placeholder body values (`REPLACE_WITH_YOUR_VALUE`) with real field mappings.")
    lines.append("- Configure authentication on each HTTP node before activation.")
    if has_webhook:
        lines.append("- The webhook path is a placeholder; secure it (auth header or signed URL) before exposing it.")
    if has_code:
        lines.append("- Review the inline `code` node before running. It only contains a placeholder transform.")
    lines.append("")
    lines.append("## Safety notes")
    lines.append("")
    lines.append("- No real API keys, tokens, phone numbers, emails, or webhooks are embedded.")
    lines.append("- This is a starting-point template, not a production-tested workflow.")
    if category in HEALTHCARE_CATEGORIES:
        lines.append("")
        lines.append(HEALTHCARE_NOTICE)
    lines.append("")
    lines.append("## Validation status")
    lines.append("")
    lines.append("- Structural validation: performed by `tools/validate_generated_pack.py`.")
    lines.append("- Behavioural validation: **not performed**. The workflow has not been imported or run in n8n.")
    lines.append("- Human review: required before importing.")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------


def write_workflow_files(item: dict[str, Any], category: str) -> dict[str, Any]:
    folder = PACK_DIR / category / item["slug"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "workflow.json").write_text(
        json.dumps(item["workflow_json"], indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    (folder / "workflow.ir.json").write_text(
        json.dumps(item["ir_json"], indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    (folder / "README.md").write_text(item["readme"], encoding="utf-8")
    return {
        "slug": item["slug"],
        "category": category,
        "folder": str(folder.relative_to(REPO_ROOT)).replace("\\", "/"),
        "pattern": item["pattern_name"],
        "riskLevel": item["risk_level"],
    }


def main() -> int:
    PACK_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    manifest_entries: list[dict[str, Any]] = []
    catalog_entries: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    seen_ids: set[str] = set()
    per_category_counts: dict[str, int] = {}

    for category, topics in CATEGORY_TOPICS.items():
        per_category_counts[category] = 0
        for i, topic in enumerate(topics):
            item = build_workflow_files(category, i, topic)
            if item["slug"] in seen_slugs:
                print(f"[generate] duplicate slug: {item['slug']}", file=sys.stderr)
                return 2
            wf_id = item["ir_json"]["id"]
            if wf_id in seen_ids:
                print(f"[generate] duplicate id: {wf_id}", file=sys.stderr)
                return 2
            seen_slugs.add(item["slug"])
            seen_ids.add(wf_id)
            entry = write_workflow_files(item, category)
            manifest_entries.append(entry)
            catalog_entries.append(item["catalog_entry"])
            per_category_counts[category] += 1

    # Catalog
    CATALOG_PATH.write_text(
        json.dumps(
            {
                "generatedAt": GEN_TIMESTAMP,
                "schema": "schemas/workflow-metadata.schema.json",
                "pack": PACK_NAME,
                "count": len(catalog_entries),
                "entries": catalog_entries,
            },
            indent=2,
            sort_keys=False,
        )
        + "\n",
        encoding="utf-8",
    )

    # Manifest
    MANIFEST_PATH.write_text(
        json.dumps(
            {
                "pack": PACK_NAME,
                "generatedAt": GEN_TIMESTAMP,
                "totalWorkflows": len(manifest_entries),
                "perCategory": per_category_counts,
                "patternCount": len(PATTERN_BUILDERS),
                "entries": manifest_entries,
            },
            indent=2,
            sort_keys=False,
        )
        + "\n",
        encoding="utf-8",
    )

    print(
        f"[generate] wrote {len(manifest_entries)} workflows "
        f"across {len(per_category_counts)} categories",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
