#!/usr/bin/env python3
"""
validate_n8n_workflow.py
========================

Static, structural compatibility validator for n8n-shaped workflow JSON
files. This tool does NOT execute the workflow and does NOT contact n8n.
It checks for the structural and safety properties an importable n8n
workflow should have.

Checks performed:
  - JSON parses
  - top-level workflow shape exists (object)
  - nodes array exists and is non-empty
  - connections object exists
  - at least one trigger node is present
  - node names are unique
  - node IDs (if present) are unique
  - node types are present and not empty
  - workflow is not active by default
  - no credentials embedded in node parameters
  - no secret-like values embedded
  - no real-looking API keys, JWTs, bearer tokens, or private keys
  - all connection references point to known node names
  - webhook workflows include a respondToWebhook or a documented output
  - code nodes are flagged for review
  - httpRequest URLs use safe placeholder hosts only
  - sticky-note safety / setup notes are present when possible

Output is a JSON report. With --json, the report is printed to stdout.
Without --json, a human-readable summary is printed.

Exit code:
  0 — pass (no errors). Warnings may be present.
  1 — at least one error.

Standard library only.

CLI:
    python tools/validate_n8n_workflow.py path/to/workflow.json
    python tools/validate_n8n_workflow.py path/to/workflow.json --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TRIGGER_TYPES = {
    "n8n-nodes-base.manualTrigger",
    "n8n-nodes-base.webhook",
    "n8n-nodes-base.scheduleTrigger",
    "n8n-nodes-base.cron",
    "n8n-nodes-base.emailReadImap",
    "n8n-nodes-base.eventTrigger",
    "n8n-nodes-base.errorTrigger",
}

# Safe placeholder hosts for HTTP urls.
SAFE_HTTP_HOSTS = {
    "api.example.com",
    "api.example.invalid",
    "example.com",
    "example.invalid",
    "localhost",
    "127.0.0.1",
}

CREDENTIAL_KEYS = {"username", "password", "apiKey", "api_key", "token",
                   "bearer", "secret", "clientSecret", "client_secret",
                   "privateKey", "private_key", "credentials"}

# Patterns for secret-like values. Conservative — focus on real-looking secrets.
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private-key-pem", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("github-token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("stripe-key", re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b")),
    ("bearer-token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}\b")),
]

# Safe placeholder tokens we accept for credential-like fields.
SAFE_PLACEHOLDERS = {
    "", "REPLACE_WITH_YOUR_VALUE", "PLACEHOLDER", "<replace_me>",
    "your-api-key", "your_api_key", "TODO", "n/a", "none",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def walk(obj: Any, path: str = ""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            new_path = f"{path}.{k}" if path else k
            yield new_path, k, v
            yield from walk(v, new_path)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            new_path = f"{path}[{i}]"
            yield new_path, None, v
            yield from walk(v, new_path)


def check_secret_patterns(text: str) -> list[str]:
    hits: list[str] = []
    if not isinstance(text, str) or not text:
        return hits
    for name, pat in SECRET_PATTERNS:
        if pat.search(text):
            hits.append(name)
    return hits


def url_host(url: str) -> str:
    m = re.match(r"^https?://([^/?#]+)", url, re.IGNORECASE)
    if not m:
        return ""
    return m.group(1).split(":")[0].lower()


def validate_workflow(doc: Any, source_path: str = "") -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    review_flags: list[str] = []
    suggested_fixes: list[str] = []

    if not isinstance(doc, dict):
        errors.append("top-level: not a JSON object")
        return _result(source_path, False, errors, warnings, review_flags, suggested_fixes,
                       node_count=0, connection_count=0)

    nodes = doc.get("nodes")
    if not isinstance(nodes, list):
        errors.append("nodes: missing or not an array")
        nodes = []
    elif not nodes:
        errors.append("nodes: empty array")

    connections = doc.get("connections")
    if not isinstance(connections, dict):
        errors.append("connections: missing or not an object")
        connections = {}

    if doc.get("active") is True:
        errors.append("active: must be false by default for generated workflows")
        suggested_fixes.append("set top-level `active` to false before commit/import")

    # Node-level checks.
    seen_names: set[str] = set()
    seen_ids: set[str] = set()
    has_trigger = False
    has_respond = False
    has_webhook = False
    code_node_names: list[str] = []

    for i, n in enumerate(nodes):
        if not isinstance(n, dict):
            errors.append(f"nodes[{i}]: not an object")
            continue
        ntype = n.get("type")
        nname = n.get("name")
        nid = n.get("id")
        if not isinstance(ntype, str) or not ntype:
            errors.append(f"nodes[{i}]: missing type")
        if not isinstance(nname, str) or not nname:
            errors.append(f"nodes[{i}]: missing name")
        else:
            if nname in seen_names:
                errors.append(f"nodes[{i}]: duplicate name {nname!r}")
            seen_names.add(nname)
        if isinstance(nid, str) and nid:
            if nid in seen_ids:
                errors.append(f"nodes[{i}]: duplicate id {nid!r}")
            seen_ids.add(nid)
        if isinstance(ntype, str):
            if ntype in TRIGGER_TYPES:
                has_trigger = True
            if ntype == "n8n-nodes-base.webhook":
                has_webhook = True
            if ntype == "n8n-nodes-base.respondToWebhook":
                has_respond = True
            if ntype == "n8n-nodes-base.code":
                code_node_names.append(nname or f"node-{i}")
                review_flags.append(f"code-node-needs-review:{nname}")

        # Parameter scans.
        params = n.get("parameters") or {}
        if not isinstance(params, dict):
            warnings.append(f"nodes[{i}] ({nname}): parameters not an object")
            params = {}

        # Credential keys.
        for ppath, key, val in walk(params, path=f"nodes[{i}].parameters"):
            if isinstance(val, str):
                # Credential keys with non-placeholder values.
                if key in CREDENTIAL_KEYS and val not in SAFE_PLACEHOLDERS:
                    errors.append(
                        f"{ppath}: credential-like field {key!r} carries a non-placeholder value"
                    )
                # Secret-pattern scan.
                hits = check_secret_patterns(val)
                for h in hits:
                    errors.append(f"{ppath}: looks like a {h} ({len(val)} chars)")

        # Top-level node 'credentials' should not contain values.
        creds = n.get("credentials")
        if isinstance(creds, dict) and creds:
            # Allow references that point to symbolic credential names only.
            for cname, cval in creds.items():
                if isinstance(cval, dict):
                    cid = cval.get("id") or ""
                    if isinstance(cid, str) and cid and not re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", cid):
                        warnings.append(f"nodes[{i}].credentials.{cname}.id: unusual id shape")
                    # Embedded values are not allowed.
                    if any(k in cval for k in ("username", "password", "token", "secret", "apiKey")):
                        errors.append(f"nodes[{i}].credentials.{cname}: embeds credential values")

        # httpRequest URL placeholder check.
        if ntype == "n8n-nodes-base.httpRequest":
            url = params.get("url") if isinstance(params, dict) else None
            if isinstance(url, str) and url:
                host = url_host(url)
                if host and host not in SAFE_HTTP_HOSTS and not host.endswith(".invalid"):
                    warnings.append(
                        f"nodes[{i}] ({nname}): httpRequest URL host {host!r} is not in the safe placeholder list"
                    )
                    suggested_fixes.append(
                        f"replace URL host on node {nname!r} with a placeholder before publishing"
                    )

    if not has_trigger:
        errors.append("workflow: no trigger node detected")
        suggested_fixes.append(
            "add one of: manualTrigger, webhook, scheduleTrigger, emailReadImap, eventTrigger"
        )

    # Connection reference checks.
    connection_count = 0
    for src, conn in (connections.items() if isinstance(connections, dict) else []):
        if src not in seen_names:
            errors.append(f"connections: source node {src!r} not in nodes list")
            continue
        if not isinstance(conn, dict):
            errors.append(f"connections[{src}]: not an object")
            continue
        for channel, branches in conn.items():
            if not isinstance(branches, list):
                warnings.append(f"connections[{src}].{channel}: not a list")
                continue
            for bi, branch in enumerate(branches):
                if not isinstance(branch, list):
                    warnings.append(f"connections[{src}].{channel}[{bi}]: not a list")
                    continue
                for link in branch:
                    if not isinstance(link, dict):
                        continue
                    target = link.get("node")
                    if not isinstance(target, str) or target not in seen_names:
                        errors.append(
                            f"connections[{src}].{channel}[{bi}]: target {target!r} not in nodes list"
                        )
                    connection_count += 1

    # Webhook needs a respond path.
    if has_webhook and not has_respond:
        warnings.append("webhook present but no respondToWebhook node found")
        suggested_fixes.append("add a respondToWebhook node, or document the response path explicitly")

    # Sticky-note safety / setup notes.
    has_sticky = any(isinstance(n, dict) and n.get("type") == "n8n-nodes-base.stickyNote" for n in nodes)
    if not has_sticky:
        warnings.append("no sticky note with setup/safety guidance present")
        suggested_fixes.append("add a sticky note describing setup and safety considerations")

    # Code node review flag is already added per node.
    if code_node_names:
        warnings.append(
            f"workflow contains {len(code_node_names)} code node(s); flagged for review"
        )

    # Done.
    passed = not errors
    return _result(
        source_path,
        passed,
        errors,
        warnings,
        review_flags,
        suggested_fixes,
        node_count=len(nodes),
        connection_count=connection_count,
        has_trigger=has_trigger,
        has_webhook=has_webhook,
        has_respond=has_respond,
        code_node_count=len(code_node_names),
    )


def _result(
    source_path: str,
    passed: bool,
    errors: list[str],
    warnings: list[str],
    review_flags: list[str],
    suggested_fixes: list[str],
    node_count: int,
    connection_count: int,
    has_trigger: bool = False,
    has_webhook: bool = False,
    has_respond: bool = False,
    code_node_count: int = 0,
) -> dict[str, Any]:
    return {
        "schema": "open-workflow-library/static-n8n-validator-v1",
        "generatedAt": now_iso(),
        "sourcePath": source_path,
        "passed": passed,
        "errors": errors,
        "warnings": warnings,
        "reviewFlags": review_flags,
        "suggestedFixes": suggested_fixes,
        "stats": {
            "nodes": node_count,
            "connections": connection_count,
            "hasTrigger": has_trigger,
            "hasWebhook": has_webhook,
            "hasRespond": has_respond,
            "codeNodes": code_node_count,
        },
        "notes": [
            "Static validation only. The workflow was NOT imported into n8n.",
            "Behavioural execution was NOT performed.",
        ],
    }


def render_md(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# n8n Workflow Static Validation")
    lines.append("")
    lines.append(f"_Generated: {report['generatedAt']}_")
    lines.append(f"_Source: `{report['sourcePath']}`_")
    lines.append("")
    lines.append(f"**Result:** {'PASS' if report['passed'] else 'FAIL'}")
    lines.append("")
    s = report["stats"]
    lines.append("## Stats")
    lines.append("")
    lines.append(f"- Nodes: {s['nodes']}")
    lines.append(f"- Connections: {s['connections']}")
    lines.append(f"- Trigger present: {s['hasTrigger']}")
    lines.append(f"- Webhook present: {s['hasWebhook']}")
    lines.append(f"- Respond present: {s['hasRespond']}")
    lines.append(f"- Code nodes: {s['codeNodes']}")
    lines.append("")
    lines.append("## Errors")
    lines.append("")
    if report["errors"]:
        for e in report["errors"]:
            lines.append(f"- {e}")
    else:
        lines.append("- _none_")
    lines.append("")
    lines.append("## Warnings")
    lines.append("")
    if report["warnings"]:
        for w in report["warnings"]:
            lines.append(f"- {w}")
    else:
        lines.append("- _none_")
    lines.append("")
    lines.append("## Review flags")
    lines.append("")
    if report["reviewFlags"]:
        for f in report["reviewFlags"]:
            lines.append(f"- {f}")
    else:
        lines.append("- _none_")
    lines.append("")
    lines.append("## Suggested fixes")
    lines.append("")
    if report["suggestedFixes"]:
        for f in report["suggestedFixes"]:
            lines.append(f"- {f}")
    else:
        lines.append("- _none_")
    lines.append("")
    lines.append("## Honesty notes")
    lines.append("")
    for n in report["notes"]:
        lines.append(f"- {n}")
    lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Static n8n workflow validator (no runtime).")
    p.add_argument("workflow_path", help="Path to the n8n workflow JSON file.")
    p.add_argument("--json", action="store_true", help="Print the JSON report to stdout.")
    p.add_argument("--md-out", help="Optional path to write the Markdown report.")
    p.add_argument("--json-out", help="Optional path to write the JSON report.")
    args = p.parse_args(argv)

    path = Path(args.workflow_path)
    if not path.exists():
        print(f"[validate-n8n] file not found: {path}", file=sys.stderr)
        return 1

    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        report = _result(str(path), False, [f"json-parse-error: {e}"], [], [], [], 0, 0)
    else:
        report = validate_workflow(doc, source_path=str(path))

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    if args.md_out:
        out = Path(args.md_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_md(report), encoding="utf-8")

    if args.json:
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=False) + "\n")
    else:
        print(
            f"[validate-n8n] result={'PASS' if report['passed'] else 'FAIL'} "
            f"errors={len(report['errors'])} warnings={len(report['warnings'])} "
            f"reviewFlags={len(report['reviewFlags'])} "
            f"nodes={report['stats']['nodes']}",
            file=sys.stderr,
        )

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
