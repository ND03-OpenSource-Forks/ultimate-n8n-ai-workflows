#!/usr/bin/env python3
"""
audit_workflows.py
==================

Read-only audit tool for the Open Workflow Library.

Walks the repository, identifies likely workflow JSON files, classifies them, and
produces:

  - reports/workflow-audit.json
  - reports/workflow-audit.md
  - catalog/workflows.index.json

Safety guarantees
-----------------
- This script NEVER modifies, moves, or deletes workflow files.
- This script NEVER executes workflow contents.
- This script NEVER makes network requests.
- This script NEVER prints actual secret values. Strings that match
  conservative secret-like patterns are reported as counts and locations,
  with the matched value replaced by "[REDACTED]" before anything is written.

Usage
-----
    python tools/audit_workflows.py

Run from the repository root. Standard library only; no third-party dependencies.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parent.parent

# Directories to skip entirely when walking. Conservative list.
SKIP_DIRS = {
    ".git",
    ".github",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".idea",
    ".vscode",
    "dist",
    "build",
    # Our own outputs — don't audit what we produced.
    "reports",
    "catalog",
    "schemas",
}

# Files / dirs we don't want to consider as workflow files even if JSON.
SKIP_FILES = {
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "workflows.index.json",
    "workflow-audit.json",
}

# Conservative secret patterns. Each one returns a category label for reporting.
# Patterns are intentionally narrow to keep the false-positive rate manageable.
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("openai-api-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("anthropic-api-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("aws-access-key-id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b")),
    ("bearer-token", re.compile(r"\bBearer\s+[A-Za-z0-9_\-\.=]{20,}\b")),
    ("private-key-block", re.compile(r"-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY-----")),
    ("jwt-like", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")),
]

# Words whose presence in a key/value pair suggests it's a credential reference
# (not necessarily a leak, but worth counting).
CREDENTIAL_KEYS = {"credentials", "credential", "apikey", "api_key", "token", "secret", "password"}

# n8n trigger node-type fragments → IR trigger kind.
N8N_TRIGGER_MAP = [
    ("webhook", "webhook"),
    ("cron", "cron"),
    ("schedule", "cron"),
    ("interval", "interval"),
    ("manualtrigger", "manual"),
    ("manual", "manual"),
    ("emailtrigger", "email"),
    ("emailreadimap", "email"),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def iter_json_files() -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(REPO_ROOT):
        # In-place filter so os.walk doesn't descend into skipped dirs.
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if not name.endswith(".json"):
                continue
            if name in SKIP_FILES:
                continue
            out.append(Path(dirpath) / name)
    return out


def sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def looks_like_n8n_workflow(doc: Any) -> bool:
    """Heuristic: does this JSON look like an n8n workflow export?"""
    if not isinstance(doc, dict):
        return False
    nodes = doc.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return False
    # n8n nodes have `type` and `parameters` at minimum.
    sample = nodes[0]
    if not isinstance(sample, dict):
        return False
    return "type" in sample and isinstance(sample.get("type"), str)


_PK_END_RE = re.compile(r"-----END\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY-----")
_BASE64_BODY_RE = re.compile(r"[A-Za-z0-9+/=]+")
_KNOWN_PLACEHOLDER_RE = re.compile(
    r"YOUR_(?:[A-Z_]+)|REPLACE_WITH_YOUR_VALUE|REPLACE_ME|PLACEHOLDER|INSERT YOUR",
    re.IGNORECASE,
)


def _is_real_private_key_block(raw_text: str, header_end: int) -> bool:
    """A BEGIN PRIVATE KEY header alone is not a leak; many template files
    contain it with a `[INSERT YOUR KEY]` placeholder body. We only flag it
    when a matching END marker exists within a reasonable window AND the body
    between BEGIN and END is base64-shaped (i.e. likely a real PEM key)."""
    tail = raw_text[header_end : header_end + 8192]
    end_m = _PK_END_RE.search(tail)
    if not end_m:
        return False
    body = tail[: end_m.start()]
    stripped = re.sub(r"[\s\"'`\\nrt]+", "", body)
    if len(stripped) < 100:
        return False
    return bool(_BASE64_BODY_RE.fullmatch(stripped))


def detect_secrets(raw_text: str) -> list[dict[str, Any]]:
    """Return one entry per (category, redacted_excerpt) match. NEVER returns the actual value."""
    findings: list[dict[str, Any]] = []
    for category, pattern in SECRET_PATTERNS:
        for m in pattern.finditer(raw_text):
            value = m.group(0)
            # Skip known placeholder strings we ourselves substitute in.
            if _KNOWN_PLACEHOLDER_RE.fullmatch(value):
                continue
            # Refinement: a lone `-----BEGIN PRIVATE KEY-----` header in a
            # template scaffold is not a leak. Require a matching END and a
            # base64-shaped body.
            if category == "private-key-block" and not _is_real_private_key_block(raw_text, m.end()):
                continue
            # Build a short, redacted excerpt: keep ~12 chars of context before/after,
            # never the matched value itself.
            start = max(0, m.start() - 12)
            end = min(len(raw_text), m.end() + 12)
            excerpt = raw_text[start:end].replace("\n", " ").replace("\r", " ")
            redacted = excerpt.replace(value, "[REDACTED]")
            findings.append(
                {
                    "category": category,
                    "redactedExcerpt": redacted,
                }
            )
    return findings


def walk_collect(doc: Any, fn) -> None:
    """Depth-first walk; call fn(node, key_path) for every dict/list visited."""
    stack: list[tuple[Any, str]] = [(doc, "")]
    while stack:
        node, path = stack.pop()
        fn(node, path)
        if isinstance(node, dict):
            for k, v in node.items():
                stack.append((v, f"{path}.{k}" if path else k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                stack.append((v, f"{path}[{i}]"))


def classify_n8n(doc: dict) -> dict[str, Any]:
    """Pull out the audit-relevant signal from an n8n workflow doc."""
    nodes = doc.get("nodes") or []
    node_types: list[str] = []
    has_code = False
    has_webhook = False
    trigger_kind = "unknown"
    integrations: list[str] = []
    credentials_required: list[str] = []

    for n in nodes:
        if not isinstance(n, dict):
            continue
        t = n.get("type")
        if not isinstance(t, str):
            continue
        node_types.append(t)
        lower = t.lower()

        # Integrations: take the part after the last "."
        short = t.split(".")[-1]
        if short:
            integrations.append(short)

        # Code nodes
        if lower.endswith(".code") or lower.endswith(".function") or lower.endswith(".functionitem"):
            has_code = True
        # Webhook node (the trigger, not "respond to webhook")
        if "webhook" in lower and "respond" not in lower:
            has_webhook = True
        # Trigger detection (first match wins)
        if trigger_kind == "unknown":
            for frag, kind in N8N_TRIGGER_MAP:
                if frag in lower:
                    trigger_kind = kind
                    break

        # Credentials: n8n stores these as `credentials: { <credType>: { id, name } }`.
        creds = n.get("credentials")
        if isinstance(creds, dict):
            for cred_type in creds.keys():
                if isinstance(cred_type, str):
                    credentials_required.append(cred_type)

    return {
        "nodeTypes": node_types,
        "integrations": sorted(set(integrations)),
        "credentialsRequired": sorted(set(credentials_required)),
        "hasCodeNode": has_code,
        "hasWebhook": has_webhook,
        "triggerType": trigger_kind,
    }


def risk_level(meta: dict[str, Any], secret_count: int) -> str:
    if secret_count > 0:
        return "high"
    if meta.get("hasCodeNode") and meta.get("hasWebhook"):
        return "high"
    if meta.get("hasCodeNode") or meta.get("hasWebhook"):
        return "medium"
    return "low"


def derive_id(path: Path) -> str:
    rel_path = rel(path)
    digest = hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:10]
    stem = path.stem
    safe = re.sub(r"[^A-Za-z0-9_\-]+", "-", stem)[:48]
    return f"{safe}-{digest}"


def derive_title(doc: Any, path: Path) -> str:
    if isinstance(doc, dict):
        name = doc.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    # Fallback: humanise filename.
    stem = path.stem
    stem = re.sub(r"^\d+[_\-]?", "", stem)  # strip leading numeric prefix
    return stem.replace("_", " ").replace("-", " ").strip() or path.stem


def derive_category(path: Path) -> str:
    parts = path.relative_to(REPO_ROOT).parts
    if len(parts) >= 2:
        return parts[0] if parts[0] != "workflows" else (parts[1] if len(parts) > 2 else parts[0])
    return parts[0] if parts else "unknown"


# ---------------------------------------------------------------------------
# Main audit
# ---------------------------------------------------------------------------


def audit() -> dict[str, Any]:
    started = now_iso()
    json_files = iter_json_files()

    total_json = len(json_files)
    likely_workflows: list[dict[str, Any]] = []
    invalid_json: list[str] = []
    hashes: dict[str, list[str]] = defaultdict(list)
    credential_reference_count = 0
    secret_findings: list[dict[str, Any]] = []
    code_node_count = 0
    webhook_node_count = 0
    integration_counter: Counter[str] = Counter()
    risk_counter: Counter[str] = Counter()
    catalog_entries: list[dict[str, Any]] = []

    for p in json_files:
        rel_p = rel(p)
        try:
            raw = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                raw = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                invalid_json.append(rel_p)
                continue
        except OSError:
            invalid_json.append(rel_p)
            continue

        try:
            doc = json.loads(raw)
        except json.JSONDecodeError:
            invalid_json.append(rel_p)
            continue

        # Hash for duplicate detection.
        try:
            file_hash = sha256_of_file(p)
            hashes[file_hash].append(rel_p)
        except OSError:
            pass

        # Secret detection on raw text (NOT the parsed doc — we want to catch
        # things even if the JSON shape is weird).
        file_secrets = detect_secrets(raw)
        for s in file_secrets:
            secret_findings.append({"sourcePath": rel_p, **s})

        # Credential-key reference count.
        def _count_cred_keys(node: Any, _path: str) -> None:
            nonlocal credential_reference_count
            if isinstance(node, dict):
                for k in node.keys():
                    if isinstance(k, str) and k.lower() in CREDENTIAL_KEYS:
                        credential_reference_count += 1

        walk_collect(doc, _count_cred_keys)

        if not looks_like_n8n_workflow(doc):
            # Still counted in total_json; not added to likely workflows.
            continue

        meta = classify_n8n(doc)
        if meta["hasCodeNode"]:
            code_node_count += 1
        if meta["hasWebhook"]:
            webhook_node_count += 1
        for integ in meta["integrations"]:
            integration_counter[integ] += 1

        rl = risk_level(meta, sum(1 for s in file_secrets))
        risk_counter[rl] += 1

        wid = derive_id(p)
        title = derive_title(doc, p)
        category = derive_category(p)

        catalog_entries.append(
            {
                "id": wid,
                "title": title,
                "framework": "n8n",
                "category": category,
                "integrations": meta["integrations"],
                "triggerType": meta["triggerType"],
                "credentialsRequired": meta["credentialsRequired"],
                "hasCodeNode": meta["hasCodeNode"],
                "hasWebhook": meta["hasWebhook"],
                "riskLevel": rl,
                "status": "indexed",
                "sourcePath": rel_p,
            }
        )

        likely_workflows.append({"id": wid, "sourcePath": rel_p})

    duplicate_groups = [
        {"sha256": h, "paths": paths}
        for h, paths in hashes.items()
        if len(paths) > 1
    ]

    top_integrations = [
        {"type": t, "count": c}
        for t, c in integration_counter.most_common(25)
    ]

    finished = now_iso()

    return {
        "generatedAt": finished,
        "startedAt": started,
        "repoRoot": rel(REPO_ROOT) or ".",
        "summary": {
            "totalJsonFiles": total_json,
            "likelyWorkflowFiles": len(likely_workflows),
            "invalidJsonFiles": len(invalid_json),
            "duplicateGroups": len(duplicate_groups),
            "credentialReferenceCount": credential_reference_count,
            "possibleSecretFindings": len(secret_findings),
            "codeNodeWorkflows": code_node_count,
            "webhookWorkflows": webhook_node_count,
        },
        "topIntegrations": top_integrations,
        "riskSummary": {k: risk_counter.get(k, 0) for k in ("low", "medium", "high", "unknown")},
        "invalidJson": invalid_json[:200],
        "duplicateGroupsSample": duplicate_groups[:50],
        "secretFindings": secret_findings,
        "catalog": catalog_entries,
    }


# ---------------------------------------------------------------------------
# Output writers
# ---------------------------------------------------------------------------


def write_reports(result: dict[str, Any]) -> None:
    reports_dir = REPO_ROOT / "reports"
    catalog_dir = REPO_ROOT / "catalog"
    reports_dir.mkdir(parents=True, exist_ok=True)
    catalog_dir.mkdir(parents=True, exist_ok=True)

    # Separate the catalog from the audit JSON: catalog is a stable artefact,
    # the audit JSON is a snapshot.
    catalog = result.pop("catalog")

    # Strict catalog matches schemas/workflow-metadata.schema.json
    (catalog_dir / "workflows.index.json").write_text(
        json.dumps(
            {
                "generatedAt": result["generatedAt"],
                "schema": "schemas/workflow-metadata.schema.json",
                "count": len(catalog),
                "entries": catalog,
            },
            indent=2,
            sort_keys=False,
        )
        + "\n",
        encoding="utf-8",
    )

    (reports_dir / "workflow-audit.json").write_text(
        json.dumps(result, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )

    (reports_dir / "workflow-audit.md").write_text(
        render_markdown(result),
        encoding="utf-8",
    )


def render_markdown(result: dict[str, Any]) -> str:
    s = result["summary"]
    risks = result["riskSummary"]
    top = result["topIntegrations"]

    lines: list[str] = []
    lines.append("# Workflow Audit Report")
    lines.append("")
    lines.append(f"_Generated: {result['generatedAt']}_")
    lines.append("")
    lines.append("This report is generated by `tools/audit_workflows.py`.")
    lines.append("The audit tool is read-only. No workflow files were modified.")
    lines.append("Secret-like values are never printed; matches are summarised as counts only.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Metric | Count |")
    lines.append("|---|---:|")
    lines.append(f"| Total JSON files scanned | {s['totalJsonFiles']} |")
    lines.append(f"| Likely workflow files (n8n) | {s['likelyWorkflowFiles']} |")
    lines.append(f"| Invalid JSON files | {s['invalidJsonFiles']} |")
    lines.append(f"| Duplicate file groups (by content hash) | {s['duplicateGroups']} |")
    lines.append(f"| Credential references | {s['credentialReferenceCount']} |")
    lines.append(f"| Possible secret findings | {s['possibleSecretFindings']} |")
    lines.append(f"| Workflows with code/function nodes | {s['codeNodeWorkflows']} |")
    lines.append(f"| Workflows with webhook nodes | {s['webhookWorkflows']} |")
    lines.append("")
    lines.append("## Risk distribution")
    lines.append("")
    lines.append("| Risk level | Workflows |")
    lines.append("|---|---:|")
    for k in ("low", "medium", "high", "unknown"):
        lines.append(f"| {k} | {risks.get(k, 0)} |")
    lines.append("")
    lines.append("Risk is a coarse heuristic based on presence of code nodes, webhooks,")
    lines.append("and possible secret findings. It is **not** a security audit.")
    lines.append("")
    lines.append("## Top detected node types / integrations")
    lines.append("")
    if top:
        lines.append("| Node type / integration | Count |")
        lines.append("|---|---:|")
        for entry in top:
            lines.append(f"| `{entry['type']}` | {entry['count']} |")
    else:
        lines.append("_No node types detected._")
    lines.append("")
    lines.append("## Possible secret findings")
    lines.append("")
    if s["possibleSecretFindings"] == 0:
        lines.append("No secret-like patterns matched. This is **not** a guarantee that the repository")
        lines.append("is secret-free; it only means the conservative pattern set used by the audit tool")
        lines.append("did not match. Treat workflow files as data, not as places to store credentials.")
    else:
        lines.append(f"{s['possibleSecretFindings']} possible match(es) found across "
                     f"the scanned files. Matched values are **redacted** in the JSON output.")
        lines.append("Review `reports/workflow-audit.json` (field `secretFindings`) and triage manually.")
    lines.append("")
    lines.append("## Recommended next actions")
    lines.append("")
    lines.append("1. Triage any items in `secretFindings`. Each entry has a category and a redacted excerpt.")
    lines.append("2. Review duplicate groups — duplicates inflate the catalog and confuse retrieval.")
    lines.append("3. For workflows flagged as `high` risk, confirm whether code/webhook usage is intentional.")
    lines.append("4. Begin populating the wiki (`wiki/`) with patterns extracted from the most common integrations.")
    lines.append("5. Define a small validator and run it against the catalog before adding cross-framework importers.")
    lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> int:
    print(f"[audit] scanning {REPO_ROOT}", file=sys.stderr)
    result = audit()
    write_reports(result)
    s = result["summary"]
    print(
        f"[audit] done: {s['totalJsonFiles']} json files, "
        f"{s['likelyWorkflowFiles']} workflows, "
        f"{s['invalidJsonFiles']} invalid, "
        f"{s['duplicateGroups']} duplicate groups, "
        f"{s['possibleSecretFindings']} possible secret findings",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
