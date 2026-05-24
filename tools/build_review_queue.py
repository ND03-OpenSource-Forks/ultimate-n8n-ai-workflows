#!/usr/bin/env python3
"""
build_review_queue.py
=====================

Aggregate every item that requires human review into a single queue.

Sources (all optional; missing files are skipped):
  - reports/repair-proposals.json
  - reports/runtime-proof/<slug>/repair-proposals.json
  - reports/runtime-proof/<slug>/learning-events.json
  - reports/runtime-proof/<slug>/validation.json
  - reports/duplicates-report.json
  - reports/unified-catalog-report.json (for high-risk workflow surfacing)

Outputs:
  - reports/review-queue.json
  - reports/review-queue.md

Every queue item has:
  id, type, severity, sourcePath, summary, recommendedAction,
  status: "pending", humanReviewRequired: true

This tool does not approve or apply anything. It only collects.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_ROOT = REPO_ROOT / "reports" / "runtime-proof"
NAMESPACE = uuid.UUID("c7b6a5d4-3e2f-1d0c-9b8a-7e6d5f4c3b2a")
OUT_JSON = REPO_ROOT / "reports" / "review-queue.json"
OUT_MD = REPO_ROOT / "reports" / "review-queue.md"

MAX_HIGH_RISK_ITEMS = 100
MAX_DUPLICATE_GROUPS = 50


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None


def make_item(
    type_: str,
    severity: str,
    source_path: str,
    summary: str,
    recommended_action: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item_id = str(uuid.uuid5(NAMESPACE, f"{type_}|{source_path}|{summary[:120]}"))
    out: dict[str, Any] = {
        "id": item_id,
        "type": type_,
        "severity": severity,
        "sourcePath": source_path,
        "summary": summary[:280],
        "recommendedAction": recommended_action[:280],
        "status": "pending",
        "humanReviewRequired": True,
    }
    if extra:
        for k, v in extra.items():
            if k not in out:
                out[k] = v
    return out


def collect_repo_repair_proposals() -> list[dict[str, Any]]:
    doc = load_json(REPO_ROOT / "reports" / "repair-proposals.json")
    if not isinstance(doc, dict):
        return []
    out: list[dict[str, Any]] = []
    for p in (doc.get("proposals") or [])[:50]:
        out.append(make_item(
            type_="repair-proposal",
            severity=p.get("severity", "medium"),
            source_path=p.get("sourcePath", ""),
            summary=f"{p.get('detectedIssue')}: {p.get('diagnosis', '')[:160]}",
            recommended_action=p.get("proposedFix", "Reviewer: see proposal."),
            extra={"workflowId": p.get("workflowId", ""),
                   "framework": p.get("framework", "unknown"),
                   "source": "reports/repair-proposals.json"},
        ))
    return out


def collect_runtime_proof_items() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Returns (repair_items, learning_items, proof_review_items)."""
    if not RUNTIME_ROOT.exists():
        return [], [], []
    repair_items: list[dict[str, Any]] = []
    learning_items: list[dict[str, Any]] = []
    proof_review_items: list[dict[str, Any]] = []
    for slug_dir in sorted(d for d in RUNTIME_ROOT.iterdir() if d.is_dir()):
        rp = load_json(slug_dir / "repair-proposals.json")
        if isinstance(rp, dict):
            for p in rp.get("proposals") or []:
                repair_items.append(make_item(
                    type_="runtime-repair-proposal",
                    severity=p.get("severity", "medium"),
                    source_path=p.get("sourcePath", ""),
                    summary=f"{p.get('detectedIssue')}: {p.get('diagnosis', '')[:160]}",
                    recommended_action=p.get("proposedFix", "Reviewer: see proposal."),
                    extra={"workflowId": p.get("workflowId", ""),
                           "framework": "n8n",
                           "slug": slug_dir.name,
                           "source": str((slug_dir / "repair-proposals.json").relative_to(REPO_ROOT)).replace("\\", "/")},
                ))
        le = load_json(slug_dir / "learning-events.json")
        if isinstance(le, dict):
            for ev in le.get("events") or []:
                rule = ev.get("proposedRule") or {}
                learning_items.append(make_item(
                    type_="learning-event",
                    severity="medium" if ev.get("failureType") in {"credential-leak", "unsafe-default"} else "low",
                    source_path=str(slug_dir.relative_to(REPO_ROOT)).replace("\\", "/"),
                    summary=f"{ev.get('failureType')}: {ev.get('failureSummary', '')[:160]}",
                    recommended_action=(
                        f"Reviewer: confirm root cause and decide whether to promote `{rule.get('id', '(none)')}` to a "
                        f"`{rule.get('kind', '(unspecified)')}` entry."
                    ),
                    extra={"workflowId": ev.get("workflowId", ""),
                           "eventId": ev.get("eventId", ""),
                           "slug": slug_dir.name,
                           "framework": "n8n",
                           "source": str((slug_dir / "learning-events.json").relative_to(REPO_ROOT)).replace("\\", "/")},
                ))
        # Proof workflows themselves need behavioural testing.
        val = load_json(slug_dir / "validation.json")
        if isinstance(val, dict):
            severity = "high" if not val.get("passed") else (
                "medium" if val.get("warnings") else "low"
            )
            proof_review_items.append(make_item(
                type_="prompt-to-n8n-proof",
                severity=severity,
                source_path=str((slug_dir / "workflow.n8n.json").relative_to(REPO_ROOT)).replace("\\", "/"),
                summary=(
                    f"prompt-to-n8n proof `{slug_dir.name}`: validation "
                    f"{'PASS' if val.get('passed') else 'FAIL'}, "
                    f"errors={len(val.get('errors') or [])}, "
                    f"warnings={len(val.get('warnings') or [])}, "
                    f"nodes={(val.get('stats') or {}).get('nodes', 0)}"
                ),
                recommended_action=(
                    "Reviewer: behavioural testing required — import into a sandbox n8n, "
                    "replace placeholders, and confirm intended behaviour."
                ),
                extra={"slug": slug_dir.name,
                       "framework": "n8n",
                       "validationPassed": bool(val.get("passed")),
                       "source": str((slug_dir / "validation.json").relative_to(REPO_ROOT)).replace("\\", "/")},
            ))
    return repair_items, learning_items, proof_review_items


def collect_high_risk_items() -> list[dict[str, Any]]:
    """High-risk workflows from the unified catalog."""
    doc = load_json(REPO_ROOT / "catalog" / "unified-workflows.index.json")
    if not isinstance(doc, dict):
        return []
    items: list[dict[str, Any]] = []
    for e in doc.get("entries") or []:
        if len(items) >= MAX_HIGH_RISK_ITEMS:
            break
        risk = (e.get("riskLevel") or "").lower()
        if risk != "high":
            continue
        items.append(make_item(
            type_="high-risk-workflow",
            severity="high",
            source_path=e.get("sourcePath") or "",
            summary=f"high-risk workflow: `{e.get('title') or '(untitled)'}` flags={e.get('qualityFlags') or []}",
            recommended_action="Reviewer: confirm webhook + code-node combo is justified; add input validation and auth.",
            extra={"workflowId": e.get("id") or "", "framework": e.get("framework") or "unknown"},
        ))
    return items


def collect_duplicate_candidates() -> list[dict[str, Any]]:
    doc = load_json(REPO_ROOT / "reports" / "duplicates-report.json")
    if not isinstance(doc, dict):
        return []
    items: list[dict[str, Any]] = []
    clusters = doc.get("clusters") or doc.get("titleClusters") or []
    for cl in clusters[:MAX_DUPLICATE_GROUPS]:
        rec = (cl.get("recommendation") or "").lower()
        if rec != "candidate-for-dedupe":
            continue
        members = cl.get("members") or []
        first_path = ""
        if members and isinstance(members, list):
            m0 = members[0]
            if isinstance(m0, dict):
                first_path = m0.get("sourcePath") or m0.get("path") or ""
        items.append(make_item(
            type_="duplicate-candidate",
            severity="low",
            source_path=first_path,
            summary=f"duplicate candidate: {len(members)} workflows share content/title",
            recommended_action="Reviewer: decide which member to keep; archive the rest with a deprecation note.",
            extra={"clusterId": cl.get("id") or "",
                   "memberCount": len(members),
                   "source": "reports/duplicates-report.json"},
        ))
    return items


def collect_generated_pack_review() -> list[dict[str, Any]]:
    """Mark the generated pack as needing behavioural testing — a single anchor item."""
    manifest = REPO_ROOT / "workflows" / "generated" / "open-workflow-library-v0" / "MANIFEST.json"
    if not manifest.exists():
        return []
    return [make_item(
        type_="generated-pack-needs-behavioural-test",
        severity="medium",
        source_path="workflows/generated/open-workflow-library-v0/MANIFEST.json",
        summary="Expansion Pack V0: 420 templates, structurally valid, NOT behaviourally tested.",
        recommended_action=(
            "Reviewer: import representative templates into a sandbox n8n, replace placeholders, "
            "and confirm intended behaviour."
        ),
        extra={"framework": "n8n"},
    )]


def build_queue() -> dict[str, Any]:
    repo_repair = collect_repo_repair_proposals()
    runtime_repair, learning, proof_review = collect_runtime_proof_items()
    high_risk = collect_high_risk_items()
    dup_candidates = collect_duplicate_candidates()
    pack_review = collect_generated_pack_review()

    items = (repo_repair + runtime_repair + learning + high_risk +
             dup_candidates + pack_review + proof_review)

    by_type = Counter(it["type"] for it in items)
    by_severity = Counter(it["severity"] for it in items)

    payload = {
        "generatedAt": now_iso(),
        "schema": "open-workflow-library/review-queue-v1",
        "summary": {
            "total": len(items),
            "byType": dict(by_type.most_common()),
            "bySeverity": dict(by_severity.most_common()),
        },
        "groups": {
            "highRiskWorkflows": [it for it in items if it["type"] == "high-risk-workflow"],
            "repairProposals": [it for it in items if it["type"] == "repair-proposal"],
            "runtimeRepairProposals": [it for it in items if it["type"] == "runtime-repair-proposal"],
            "learningEvents": [it for it in items if it["type"] == "learning-event"],
            "duplicateCandidates": [it for it in items if it["type"] == "duplicate-candidate"],
            "generatedPackReview": [it for it in items if it["type"] == "generated-pack-needs-behavioural-test"],
            "promptToN8nProofs": [it for it in items if it["type"] == "prompt-to-n8n-proof"],
        },
        "items": items,
    }
    return payload


def render_md(payload: dict[str, Any]) -> str:
    s = payload["summary"]
    lines: list[str] = []
    lines.append("# Human Review Queue")
    lines.append("")
    lines.append(f"_Generated: {payload['generatedAt']}_")
    lines.append("")
    lines.append("Nothing in this file is approved or applied. Every item is `status: pending`")
    lines.append("with `humanReviewRequired: true`.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Total items: **{s['total']}**")
    lines.append("")
    lines.append("By type:")
    for k, v in s["byType"].items():
        lines.append(f"- `{k}`: {v}")
    lines.append("")
    lines.append("By severity:")
    for k, v in s["bySeverity"].items():
        lines.append(f"- `{k}`: {v}")
    lines.append("")
    lines.append("## Groups")
    lines.append("")
    for name, items in payload["groups"].items():
        lines.append(f"### {name} ({len(items)})")
        lines.append("")
        if not items:
            lines.append("- _none_")
            lines.append("")
            continue
        for it in items[:25]:
            lines.append(f"- `{it['severity']}` `{it['type']}` — {it['summary']}")
        if len(items) > 25:
            lines.append(f"- _… {len(items) - 25} more in JSON_")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build the human review queue.")
    p.add_argument("--out-json", default=str(OUT_JSON))
    p.add_argument("--out-md", default=str(OUT_MD))
    args = p.parse_args(argv)

    payload = build_queue()

    out_json = Path(args.out_json)
    out_md = Path(args.out_md)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    out_md.write_text(render_md(payload), encoding="utf-8")
    print(
        f"[review-queue] total={payload['summary']['total']} "
        f"types={payload['summary']['byType']} "
        f"sev={payload['summary']['bySeverity']}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
