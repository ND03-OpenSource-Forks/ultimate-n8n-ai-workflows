#!/usr/bin/env python3
"""
propose_runtime_repair.py
=========================

Read a runtime-proof validation result and emit human-reviewable repair
proposals against `schemas/repair-proposal.schema.json`. Proposals are
written next to the validation result; nothing is applied automatically.

Usage:
    # Single proof directory:
    python tools/propose_runtime_repair.py reports/runtime-proof/<slug>/

    # All proof directories under reports/runtime-proof/:
    python tools/propose_runtime_repair.py --all

Outputs (per slug):
    reports/runtime-proof/<slug>/repair-proposals.json
    reports/runtime-proof/<slug>/repair-proposals.md

Each proposal carries:
    requiresHumanReview: true
    status: "proposed"
    framework: "n8n"
    detectedIssue, severity, diagnosis, proposedFix
    patchSummary, validationBefore, validationAfter

This tool does not modify the generated workflow.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_ROOT = REPO_ROOT / "reports" / "runtime-proof"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def severity_for(detected_issue: str, from_errors: bool) -> str:
    if from_errors:
        if any(k in detected_issue for k in ("secret", "credential", "private-key", "jwt",
                                              "active", "duplicate", "missing-trigger")):
            return "critical"
        return "high"
    # warning-derived
    if "code-node" in detected_issue or "webhook" in detected_issue:
        return "medium"
    return "low"


def classify_error(err: str) -> tuple[str, str, str]:
    """Return (detectedIssue, diagnosis, proposedFix) for one error string."""
    e = err.lower()
    if "credential-like field" in e or "embeds credential" in e:
        return (
            "n8n-credentials-embedded",
            "A credential-like field carries a non-placeholder value.",
            "Reviewer: replace the value with a placeholder, move credentials to an n8n credential reference, and rotate any exposed secret.",
        )
    if any(s in e for s in ("aws-access-key", "private-key", "jwt", "github-token",
                            "slack-token", "stripe-key", "google-api-key", "bearer-token")):
        return (
            "n8n-secret-pattern-detected",
            "A node parameter value matches a known secret pattern.",
            "Reviewer: redact the value, replace with a placeholder, and rotate any real credential.",
        )
    if "active: must be false" in e:
        return (
            "n8n-active-true-default",
            "Workflow `active` is true by default; generated workflows must default to inactive.",
            "Reviewer: set top-level `active` to `false` before importing.",
        )
    if "no trigger node detected" in e:
        return (
            "n8n-missing-trigger",
            "Workflow has no trigger node.",
            "Reviewer: add a manualTrigger, webhook, scheduleTrigger, or other trigger node.",
        )
    if "duplicate name" in e:
        return (
            "n8n-duplicate-node-name",
            "Two nodes share the same `name`; n8n connection lookup is keyed on name.",
            "Reviewer: rename the duplicate node to a unique value and update its connection references.",
        )
    if "duplicate id" in e:
        return (
            "n8n-duplicate-node-id",
            "Two nodes share the same `id`.",
            "Reviewer: regenerate one of the duplicate IDs to be unique.",
        )
    if "target" in e and "not in nodes list" in e:
        return (
            "n8n-broken-connection-target",
            "A connection points to a node name that does not exist.",
            "Reviewer: remove the dead connection or add the missing target node.",
        )
    if "missing type" in e:
        return (
            "n8n-node-missing-type",
            "A node has no `type`.",
            "Reviewer: assign one of the conservative node types from the exporter whitelist.",
        )
    if "missing name" in e:
        return (
            "n8n-node-missing-name",
            "A node has no `name`.",
            "Reviewer: give the node a unique, human-readable name.",
        )
    if "json-parse-error" in e:
        return (
            "n8n-json-parse-error",
            "The workflow file is not valid JSON.",
            "Reviewer: fix the JSON syntax so the workflow can be parsed.",
        )
    return (
        "n8n-validation-error",
        f"Validator reported an error: {err}",
        "Reviewer: investigate the validator output and address the root cause.",
    )


def classify_warning(warn: str) -> tuple[str, str, str] | None:
    w = warn.lower()
    if "no respondtowebhook" in w or "webhook present but no respond" in w:
        return (
            "n8n-webhook-missing-respond",
            "Webhook trigger present but no respondToWebhook node found.",
            "Reviewer: add a respondToWebhook node at the end of the main path, or explicitly document the response path.",
        )
    if "no sticky note" in w:
        return (
            "n8n-missing-setup-note",
            "Workflow has no sticky note with setup or safety guidance.",
            "Reviewer: add a sticky note describing setup, placeholders to replace, and any safety considerations.",
        )
    if "url host" in w and "safe placeholder" in w:
        return (
            "n8n-http-url-not-placeholder",
            "An httpRequest URL host is outside the safe placeholder allow-list.",
            "Reviewer: replace the URL host with api.example.com or another documented placeholder before publishing.",
        )
    if "code node" in w:
        return (
            "n8n-code-node-review",
            "Workflow contains code nodes; these need explicit human review.",
            "Reviewer: confirm each code node is necessary, cap input size, log enough to debug, and avoid putting secrets in jsCode.",
        )
    if "parameters not an object" in w:
        return (
            "n8n-node-parameters-shape",
            "A node's `parameters` field is not an object.",
            "Reviewer: replace the value with an object or remove the field.",
        )
    return None


def collect_proposals_for(slug_dir: Path) -> list[dict[str, Any]]:
    validation_path = slug_dir / "validation.json"
    workflow_path = slug_dir / "workflow.n8n.json"
    val = load_json(validation_path)
    if not isinstance(val, dict):
        return []

    workflow_id_hint = ""
    workflow_doc = load_json(workflow_path)
    if isinstance(workflow_doc, dict):
        workflow_id_hint = (
            workflow_doc.get("id")
            or (workflow_doc.get("meta") or {}).get("sourceIrId")
            or ""
        )

    source_path = val.get("sourcePath") or str(workflow_path.relative_to(REPO_ROOT)).replace("\\", "/")
    framework = "n8n"

    errors_before = list(val.get("errors") or [])
    proposals: list[dict[str, Any]] = []
    seen: set[str] = set()

    for err in errors_before:
        detected, diagnosis, fix = classify_error(err)
        key = f"{detected}|{err}"
        if key in seen:
            continue
        seen.add(key)
        sev = severity_for(detected, from_errors=True)
        proposals.append(_make_proposal(
            workflow_id=workflow_id_hint or slug_dir.name,
            source_path=source_path,
            framework=framework,
            detected_issue=detected,
            severity=sev,
            diagnosis=f"{diagnosis} (raw: {err})",
            proposed_fix=fix,
            validation_before={"status": "invalid", "errors": errors_before[:8]},
        ))

    for warn in val.get("warnings") or []:
        cls = classify_warning(warn)
        if not cls:
            continue
        detected, diagnosis, fix = cls
        key = f"{detected}|{warn}"
        if key in seen:
            continue
        seen.add(key)
        sev = severity_for(detected, from_errors=False)
        before_status = "invalid" if errors_before else "needs-review"
        proposals.append(_make_proposal(
            workflow_id=workflow_id_hint or slug_dir.name,
            source_path=source_path,
            framework=framework,
            detected_issue=detected,
            severity=sev,
            diagnosis=f"{diagnosis} (raw: {warn})",
            proposed_fix=fix,
            validation_before={"status": before_status, "errors": list(val.get("errors") or [])[:8]},
        ))

    return proposals


def _make_proposal(
    workflow_id: str,
    source_path: str,
    framework: str,
    detected_issue: str,
    severity: str,
    diagnosis: str,
    proposed_fix: str,
    validation_before: dict[str, Any],
) -> dict[str, Any]:
    ts = now_iso()
    return {
        "workflowId": workflow_id,
        "sourcePath": source_path,
        "framework": framework,
        "detectedIssue": detected_issue,
        "severity": severity,
        "diagnosis": diagnosis,
        "proposedFix": proposed_fix,
        "patchSummary": {
            "format": "structured",
            "patch": "",
            "changedFields": [],
        },
        "validationBefore": validation_before,
        "validationAfter": {
            "status": "unvalidated",
            "errors": [],
        },
        "requiresHumanReview": True,
        "status": "proposed",
        "createdAt": ts,
        "updatedAt": ts,
    }


def render_md(slug: str, proposals: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    lines.append(f"# Runtime Repair Proposals: `{slug}`")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_")
    lines.append("")
    lines.append("These are **proposals only**. No workflow file is modified by this tool.")
    lines.append("Every proposal carries `requiresHumanReview: true` and `status: \"proposed\"`.")
    lines.append("")
    if not proposals:
        lines.append("- _No proposals: validation found no errors and no warnings worth proposing._")
        lines.append("")
        return "\n".join(lines) + "\n"
    lines.append(f"Total: **{len(proposals)}**")
    lines.append("")
    lines.append("| Severity | Detected issue | Source |")
    lines.append("|---|---|---|")
    for p in proposals:
        lines.append(f"| `{p['severity']}` | `{p['detectedIssue']}` | `{p['sourcePath']}` |")
    lines.append("")
    lines.append("## Details")
    lines.append("")
    for i, p in enumerate(proposals, 1):
        lines.append(f"### {i}. {p['detectedIssue']} ({p['severity']})")
        lines.append("")
        lines.append(f"- Workflow: `{p['workflowId']}`")
        lines.append(f"- Source: `{p['sourcePath']}`")
        lines.append(f"- Diagnosis: {p['diagnosis']}")
        lines.append(f"- Proposed fix: {p['proposedFix']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def process_slug(slug_dir: Path) -> tuple[int, Path | None]:
    proposals = collect_proposals_for(slug_dir)
    out_json = slug_dir / "repair-proposals.json"
    out_md = slug_dir / "repair-proposals.md"
    payload = {
        "generatedAt": now_iso(),
        "schema": "schemas/repair-proposal.schema.json",
        "slug": slug_dir.name,
        "total": len(proposals),
        "proposals": proposals,
    }
    out_json.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    out_md.write_text(render_md(slug_dir.name, proposals), encoding="utf-8")
    return len(proposals), out_json


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Emit repair proposals from a runtime-proof validation result.",
    )
    p.add_argument("slug_dir", nargs="?", help="Path to reports/runtime-proof/<slug>/")
    p.add_argument("--all", action="store_true", help="Process every subdirectory under reports/runtime-proof/")
    args = p.parse_args(argv)

    targets: list[Path] = []
    if args.all:
        if RUNTIME_ROOT.exists():
            targets = sorted(d for d in RUNTIME_ROOT.iterdir() if d.is_dir())
    elif args.slug_dir:
        targets = [Path(args.slug_dir)]
    else:
        p.error("provide a slug_dir path or use --all")

    total_proposals = 0
    for t in targets:
        if not t.exists():
            print(f"[runtime-repair] skip missing: {t}", file=sys.stderr)
            continue
        count, out = process_slug(t)
        total_proposals += count
        print(f"[runtime-repair] {t.name}: proposals={count} out={out.relative_to(REPO_ROOT) if out else '(none)'}",
              file=sys.stderr)

    print(f"[runtime-repair] done total_proposals={total_proposals}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
