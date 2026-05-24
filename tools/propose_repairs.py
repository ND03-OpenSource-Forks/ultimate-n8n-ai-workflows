#!/usr/bin/env python3
"""
propose_repairs.py
==================

Generate human-reviewable repair proposals from the unified catalog and the
audit report. This is **not** an automatic repair engine. The tool only emits
proposals; it never modifies workflow files.

Inputs:
  - reports/workflow-audit.json
  - catalog/unified-workflows.index.json

Outputs:
  - reports/repair-proposals.json
  - reports/repair-proposals.md

Each proposal follows schemas/repair-proposal.schema.json as closely as
possible. All proposals carry:
  - requiresHumanReview: true
  - status            : "proposed"

Standard library only.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
AUDIT_JSON = REPO_ROOT / "reports" / "workflow-audit.json"
UNIFIED_PATH = REPO_ROOT / "catalog" / "unified-workflows.index.json"
REPORT_JSON = REPO_ROOT / "reports" / "repair-proposals.json"
REPORT_MD = REPO_ROOT / "reports" / "repair-proposals.md"

MAX_PROPOSALS = 500  # Keep the queue reviewable.
REGULATED_CATEGORIES = {"healthcare-admin", "homecare-admin", "legal-admin", "finance-admin"}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_load(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError):
        return None


def make_proposal(
    entry: dict[str, Any],
    detected_issue: str,
    severity: str,
    diagnosis: str,
    proposed_fix: str,
    changed_fields: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "workflowId": entry.get("id") or "",
        "sourcePath": entry.get("sourcePath") or "",
        "framework": entry.get("framework") or "unknown",
        "detectedIssue": detected_issue,
        "severity": severity,
        "diagnosis": diagnosis,
        "proposedFix": proposed_fix,
        "patchSummary": {
            "format": "structured",
            "patch": "",
            "changedFields": changed_fields or [],
        },
        "validationBefore": {
            "status": "unvalidated",
            "errors": [],
        },
        "validationAfter": {
            "status": "unvalidated",
            "errors": [],
        },
        "requiresHumanReview": True,
        "status": "proposed",
        "createdAt": now_iso(),
        "updatedAt": now_iso(),
    }


def collect_proposals() -> list[dict[str, Any]]:
    unified = safe_load(UNIFIED_PATH)
    if not isinstance(unified, dict):
        return []
    entries = unified.get("entries") or []
    proposals: list[dict[str, Any]] = []

    for e in entries:
        if len(proposals) >= MAX_PROPOSALS:
            break
        risk = (e.get("riskLevel") or "").lower()
        category = (e.get("category") or "").lower()
        flags = set(e.get("qualityFlags") or [])
        origin = e.get("origin")
        title = e.get("title") or "(untitled)"

        # 1. High-risk workflows
        if risk == "high":
            proposals.append(make_proposal(
                e,
                detected_issue="high-risk-workflow",
                severity="high",
                diagnosis=(
                    f"Workflow `{title}` is flagged high risk: it contains both a code/function "
                    "node and a webhook trigger, or carries other escalating signals. High-risk "
                    "workflows can expose arbitrary code execution to inbound requests."
                ),
                proposed_fix=(
                    "Reviewer: confirm the code node is necessary; constrain webhook input with "
                    "schema validation and an idempotency check before the code node runs; add "
                    "a documented authentication header on the webhook."
                ),
                changed_fields=["nodes[].parameters", "settings"],
            ))
            continue  # Avoid stacking many proposals on the same entry.

        # 2. Inline code node present
        if e.get("hasCodeNode"):
            proposals.append(make_proposal(
                e,
                detected_issue="inline-code-node-review",
                severity="medium",
                diagnosis=(
                    f"Workflow `{title}` uses an inline code/function node. Inline code is "
                    "harder to audit and can drift from the rest of the workflow's contract."
                ),
                proposed_fix=(
                    "Reviewer: confirm the code node is the simplest correct option; document "
                    "what it does in a comment block at the top of the node; cap input size; "
                    "log enough context to debug failures without exposing sensitive data."
                ),
                changed_fields=["nodes[code].parameters.jsCode"],
            ))
            continue

        # 3. Webhook present, no safety note flag from quality scoring
        if e.get("hasWebhook"):
            proposals.append(make_proposal(
                e,
                detected_issue="webhook-needs-safety-note",
                severity="medium",
                diagnosis=(
                    f"Workflow `{title}` exposes a webhook endpoint. The catalog entry does not "
                    "include explicit setup/safety notes covering authentication and idempotency."
                ),
                proposed_fix=(
                    "Reviewer: add documented authentication (signed URL, HMAC header, or "
                    "API gateway key); apply the idempotent-webhook pattern (wiki/patterns); "
                    "rate-limit at the gateway; document the expected payload shape."
                ),
                changed_fields=["README.md", "nodes[webhook].parameters"],
            ))
            continue

        # 4. Unknown / missing category or useCase
        if "unknown-category" in flags or "non-standard-category" in flags or not category:
            proposals.append(make_proposal(
                e,
                detected_issue="missing-or-unknown-category",
                severity="low",
                diagnosis=(
                    f"Workflow `{title}` has category `{e.get('category')}`, which is missing "
                    "or not a known standard category."
                ),
                proposed_fix=(
                    "Reviewer: assign one of the known categories from "
                    "docs/supported-frameworks.md or the expansion-pack list, or add a new "
                    "category with a documented rationale."
                ),
                changed_fields=["category", "useCase"],
            ))
            continue

        # 5. Credential placeholders need setup notes (generated pack)
        if origin == "generated-pack" and "missing-setup-notes" in flags:
            proposals.append(make_proposal(
                e,
                detected_issue="missing-setup-notes",
                severity="low",
                diagnosis=(
                    f"Generated template `{title}` is missing setup notes that explain how "
                    "to replace placeholder credentials before importing."
                ),
                proposed_fix=(
                    "Reviewer: update the template README to list every placeholder used and "
                    "the steps to replace each one with real credentials, including auth setup "
                    "for HTTP nodes."
                ),
                changed_fields=["README.md"],
            ))
            continue

        # 6. Regulated category without safety note
        if category in REGULATED_CATEGORIES and "missing-safety-note-regulated" in flags:
            proposals.append(make_proposal(
                e,
                detected_issue="missing-safety-note-regulated",
                severity="high",
                diagnosis=(
                    f"Workflow `{title}` is in a regulated category (`{category}`) but its "
                    "README does not carry the required administrative-only notice."
                ),
                proposed_fix=(
                    "Reviewer: add the required administrative-only notice ('This workflow "
                    "supports administrative operations only. It does not provide medical "
                    "diagnosis, treatment advice, or replace licensed clinical judgment.')."
                ),
                changed_fields=["README.md"],
            ))
            continue

        # 7. Broken / deprecated status
        status = (e.get("status") or "").lower()
        if status in {"broken", "deprecated"}:
            proposals.append(make_proposal(
                e,
                detected_issue=f"status-{status}",
                severity="medium",
                diagnosis=(
                    f"Workflow `{title}` is marked `{status}` in the catalog."
                ),
                proposed_fix=(
                    "Reviewer: either repair and revalidate, archive with a documented "
                    "replacement, or remove from the catalog with a deprecation note."
                ),
                changed_fields=["status"],
            ))
            continue

    return proposals


def render_md(payload: dict[str, Any]) -> str:
    s = payload["summary"]
    by_issue = payload["byIssue"]
    by_severity = payload["bySeverity"]
    lines: list[str] = []
    lines.append("# Repair Proposals")
    lines.append("")
    lines.append(f"_Generated: {payload['generatedAt']}_")
    lines.append("")
    lines.append(
        "These are **proposals only**. No workflow files are modified by this tool. "
        "Every proposal carries `requiresHumanReview: true` and `status: \"proposed\"`."
    )
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Total proposals: **{s['total']}**")
    lines.append(f"- Cap per run: {s['cap']}")
    lines.append("")
    lines.append("By severity:")
    for k, v in by_severity.items():
        lines.append(f"- `{k}`: {v}")
    lines.append("")
    lines.append("By detected issue:")
    for k, v in by_issue.items():
        lines.append(f"- `{k}`: {v}")
    lines.append("")
    lines.append("## Sample proposals (first 20)")
    lines.append("")
    lines.append("| Severity | Issue | Workflow | Source |")
    lines.append("|---|---|---|---|")
    for p in payload["proposals"][:20]:
        wid = (p.get("workflowId") or "")[:30]
        src = p.get("sourcePath") or ""
        lines.append(f"| `{p['severity']}` | `{p['detectedIssue']}` | `{wid}` | `{src}` |")
    lines.append("")
    lines.append("## Process")
    lines.append("")
    lines.append("1. Each proposal is a row in `reports/repair-proposals.json`.")
    lines.append("2. A maintainer reviews each proposal and sets `status` to one of `accepted`, "
                 "`rejected`, or leaves it `proposed`.")
    lines.append("3. Only `accepted` proposals are eligible for application, and application is "
                 "still a separate, manual step.")
    lines.append("4. This tool does not amend the workflow files. It only emits proposals.")
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    proposals = collect_proposals()
    by_issue = Counter(p["detectedIssue"] for p in proposals)
    by_severity = Counter(p["severity"] for p in proposals)

    payload = {
        "generatedAt": now_iso(),
        "schema": "schemas/repair-proposal.schema.json",
        "summary": {
            "total": len(proposals),
            "cap": MAX_PROPOSALS,
        },
        "byIssue": dict(by_issue.most_common()),
        "bySeverity": dict(by_severity.most_common()),
        "proposals": proposals,
    }
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    REPORT_MD.write_text(render_md(payload), encoding="utf-8")
    print(
        f"[repair] proposals={len(proposals)} by_severity={dict(by_severity)} "
        f"by_issue={dict(by_issue)}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
