#!/usr/bin/env python3
"""
create_learning_event.py
========================

Capture evidence (learning events) from a runtime-proof validation result
and any associated repair proposals. Learning events conform to
`schemas/learning-event.schema.json`.

Learning events are evidence, not changes. They are NOT applied to the
generator, the wiki, or the repair rules. Promotion requires human review.

Usage:
    python tools/create_learning_event.py reports/runtime-proof/<slug>/
    python tools/create_learning_event.py --all

Output (per slug):
    reports/runtime-proof/<slug>/learning-events.json
    reports/runtime-proof/<slug>/learning-events.md

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_ROOT = REPO_ROOT / "reports" / "runtime-proof"
NAMESPACE = uuid.UUID("8b7a6c5d-4e3f-2d1c-0b9a-8e7d6f5c4b3a")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
        return None


FAILURE_TYPE_MAP = {
    "n8n-credentials-embedded": "credential-leak",
    "n8n-secret-pattern-detected": "credential-leak",
    "n8n-active-true-default": "unsafe-default",
    "n8n-missing-trigger": "schema-mismatch",
    "n8n-duplicate-node-name": "schema-mismatch",
    "n8n-duplicate-node-id": "schema-mismatch",
    "n8n-broken-connection-target": "broken-graph",
    "n8n-node-missing-type": "schema-mismatch",
    "n8n-node-missing-name": "schema-mismatch",
    "n8n-webhook-missing-respond": "incomplete-output-path",
    "n8n-missing-setup-note": "missing-documentation",
    "n8n-http-url-not-placeholder": "unsafe-default",
    "n8n-code-node-review": "review-required",
    "n8n-node-parameters-shape": "schema-mismatch",
    "n8n-json-parse-error": "schema-mismatch",
    "n8n-validation-error": "validation-error",
}


def proposed_rule_for(issue: str) -> dict[str, Any] | None:
    rules: dict[str, dict[str, str]] = {
        "n8n-webhook-missing-respond": {
            "kind": "repair-rule",
            "id": "n8n-add-respond-after-webhook",
            "body": (
                "When a webhook trigger is present and no respondToWebhook node exists, "
                "append a respondToWebhook node at the end of the main path. Do not invent "
                "the response body — leave a placeholder for human review."
            ),
        },
        "n8n-missing-setup-note": {
            "kind": "wiki-pattern",
            "id": "n8n-setup-note-pattern",
            "body": (
                "Every generated n8n workflow should include a sticky note listing the "
                "placeholders that must be replaced, required credentials, and a 'not "
                "behaviourally validated' disclaimer."
            ),
        },
        "n8n-http-url-not-placeholder": {
            "kind": "repair-rule",
            "id": "n8n-http-url-placeholder",
            "body": (
                "httpRequest nodes in generated workflows must use a documented placeholder "
                "host (api.example.com, api.example.invalid). Real hosts require human review."
            ),
        },
        "n8n-code-node-review": {
            "kind": "wiki-failure-case",
            "id": "n8n-code-node-review-required",
            "body": (
                "Code nodes in generated workflows need explicit human review: confirm "
                "necessity, cap input size, log responsibly, and keep secrets out of jsCode."
            ),
        },
        "n8n-active-true-default": {
            "kind": "repair-rule",
            "id": "n8n-active-false-default",
            "body": "Generated workflows must default `active` to false.",
        },
        "n8n-credentials-embedded": {
            "kind": "repair-rule",
            "id": "n8n-no-embedded-credentials",
            "body": (
                "Credential-like parameters must use safe placeholders. Real values must "
                "be moved to n8n credential references and rotated if previously exposed."
            ),
        },
        "n8n-secret-pattern-detected": {
            "kind": "repair-rule",
            "id": "n8n-no-secret-patterns",
            "body": (
                "Workflow parameter values must not match known secret patterns. Redact, "
                "replace with placeholders, and rotate exposed credentials."
            ),
        },
    }
    return rules.get(issue)


def collect_learning_events(slug_dir: Path) -> list[dict[str, Any]]:
    validation_path = slug_dir / "validation.json"
    workflow_path = slug_dir / "workflow.n8n.json"
    proposals_path = slug_dir / "repair-proposals.json"
    val = load_json(validation_path)
    if not isinstance(val, dict):
        return []
    workflow_doc = load_json(workflow_path) or {}
    proposals_doc = load_json(proposals_path) or {}
    proposals = proposals_doc.get("proposals") or []

    workflow_id = (workflow_doc.get("id") or
                   (workflow_doc.get("meta") or {}).get("sourceIrId") or
                   slug_dir.name)
    source_path = val.get("sourcePath") or ""

    events: list[dict[str, Any]] = []
    seen: set[str] = set()

    # 1. One event per error.
    for err in val.get("errors") or []:
        ev = _make_event_from(
            issue_key=_issue_key_from_error(err),
            failure_summary=f"static n8n validation error: {err}",
            root_cause="generator produced output that violates the n8n compatibility checks",
            workflow_id=workflow_id,
            source_path=source_path,
            evidence_excerpts=[{"kind": "validation-error", "ref": source_path, "excerpt": err[:200]}],
            confidence=0.75,
        )
        key = ev["proposedRule"]["id"] if ev.get("proposedRule") else ev["failureType"] + ":" + err[:60]
        if key not in seen:
            seen.add(key)
            events.append(ev)

    # 2. One event per material warning (those mapped in classify_warning).
    for warn in val.get("warnings") or []:
        ik = _issue_key_from_warning(warn)
        if not ik:
            continue
        ev = _make_event_from(
            issue_key=ik,
            failure_summary=f"static n8n validation warning: {warn}",
            root_cause="generator output is structurally valid but missing a safety or completeness property",
            workflow_id=workflow_id,
            source_path=source_path,
            evidence_excerpts=[{"kind": "validation-error", "ref": source_path, "excerpt": warn[:200]}],
            confidence=0.6,
        )
        key = ev["proposedRule"]["id"] if ev.get("proposedRule") else ev["failureType"] + ":" + warn[:60]
        if key not in seen:
            seen.add(key)
            events.append(ev)

    # 3. Link in repair proposals as evidence.
    if proposals and events:
        ref = str((slug_dir / "repair-proposals.json").relative_to(REPO_ROOT)).replace("\\", "/")
        for ev in events:
            ev["evidence"].append({"kind": "external-link", "ref": ref})

    return events


def _issue_key_from_error(err: str) -> str:
    e = err.lower()
    if "credential" in e or "embeds credential" in e:
        return "n8n-credentials-embedded"
    if any(s in e for s in ("aws-access-key", "private-key", "jwt", "github-token",
                            "slack-token", "stripe-key", "google-api-key", "bearer-token")):
        return "n8n-secret-pattern-detected"
    if "active: must be false" in e:
        return "n8n-active-true-default"
    if "no trigger node detected" in e:
        return "n8n-missing-trigger"
    if "duplicate name" in e:
        return "n8n-duplicate-node-name"
    if "duplicate id" in e:
        return "n8n-duplicate-node-id"
    if "target" in e and "not in nodes list" in e:
        return "n8n-broken-connection-target"
    if "missing type" in e:
        return "n8n-node-missing-type"
    if "missing name" in e:
        return "n8n-node-missing-name"
    if "json-parse-error" in e:
        return "n8n-json-parse-error"
    return "n8n-validation-error"


def _issue_key_from_warning(warn: str) -> str | None:
    w = warn.lower()
    if "no respondtowebhook" in w or "webhook present but no respond" in w:
        return "n8n-webhook-missing-respond"
    if "no sticky note" in w:
        return "n8n-missing-setup-note"
    if "url host" in w and "safe placeholder" in w:
        return "n8n-http-url-not-placeholder"
    if "code node" in w:
        return "n8n-code-node-review"
    if "parameters not an object" in w:
        return "n8n-node-parameters-shape"
    return None


def _make_event_from(
    issue_key: str,
    failure_summary: str,
    root_cause: str,
    workflow_id: str,
    source_path: str,
    evidence_excerpts: list[dict[str, Any]],
    confidence: float,
) -> dict[str, Any]:
    failure_type = FAILURE_TYPE_MAP.get(issue_key, "unknown")
    event_id = str(uuid.uuid5(NAMESPACE, f"{workflow_id}|{issue_key}|{failure_summary[:120]}"))
    event: dict[str, Any] = {
        "eventId": event_id,
        "source": "validation",
        "workflowId": workflow_id,
        "framework": "n8n",
        "failureType": failure_type,
        "failureSummary": failure_summary[:280],
        "rootCause": root_cause,
        "confidence": confidence,
        "evidence": list(evidence_excerpts),
        "humanReviewStatus": "pending",
        "appliedToWiki": False,
        "createdAt": now_iso(),
    }
    rule = proposed_rule_for(issue_key)
    if rule:
        event["proposedRule"] = rule
    return event


def render_md(slug: str, events: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    lines.append(f"# Learning Events: `{slug}`")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_")
    lines.append("")
    lines.append("These are **evidence records only**. They are NOT applied to the generator,")
    lines.append("the curated wiki, or the repair rules. Promotion requires human review.")
    lines.append("")
    if not events:
        lines.append("- _No learning events: validation produced nothing worth recording._")
        lines.append("")
        return "\n".join(lines) + "\n"
    lines.append(f"Total: **{len(events)}**")
    lines.append("")
    lines.append("| Failure type | Confidence | Proposed rule |")
    lines.append("|---|---:|---|")
    for ev in events:
        rule_id = (ev.get("proposedRule") or {}).get("id") or "_none_"
        lines.append(f"| `{ev['failureType']}` | {ev.get('confidence', 0):.2f} | `{rule_id}` |")
    lines.append("")
    lines.append("## Details")
    lines.append("")
    for i, ev in enumerate(events, 1):
        lines.append(f"### {i}. {ev['failureType']}")
        lines.append("")
        lines.append(f"- Workflow: `{ev['workflowId']}`")
        lines.append(f"- Summary: {ev['failureSummary']}")
        lines.append(f"- Root cause: {ev['rootCause']}")
        if ev.get("proposedRule"):
            r = ev["proposedRule"]
            lines.append(f"- Proposed rule (`{r.get('kind')}`/`{r.get('id')}`): {r.get('body')}")
        lines.append(f"- Confidence: {ev.get('confidence', 0):.2f}")
        lines.append(f"- Status: `{ev['humanReviewStatus']}` (`appliedToWiki={ev['appliedToWiki']}`)")
        lines.append("")
    return "\n".join(lines) + "\n"


def process_slug(slug_dir: Path) -> int:
    events = collect_learning_events(slug_dir)
    payload = {
        "generatedAt": now_iso(),
        "schema": "schemas/learning-event.schema.json",
        "slug": slug_dir.name,
        "total": len(events),
        "events": events,
    }
    (slug_dir / "learning-events.json").write_text(
        json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    (slug_dir / "learning-events.md").write_text(
        render_md(slug_dir.name, events), encoding="utf-8"
    )
    return len(events)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Create learning events from runtime-proof validation/repair output.",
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
        p.error("provide a slug_dir or use --all")

    total = 0
    for t in targets:
        if not t.exists():
            print(f"[learning-event] skip missing: {t}", file=sys.stderr)
            continue
        c = process_slug(t)
        total += c
        print(f"[learning-event] {t.name}: events={c}", file=sys.stderr)
    print(f"[learning-event] done total_events={total}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
