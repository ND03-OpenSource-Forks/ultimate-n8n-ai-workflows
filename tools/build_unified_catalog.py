#!/usr/bin/env python3
"""
build_unified_catalog.py
========================

Merge the repository-wide catalog (produced by audit_workflows.py) and the
generated-pack catalog (produced by generate_expansion_pack.py) into a single
reviewable unified catalog.

Outputs:
  - catalog/unified-workflows.index.json
  - reports/unified-catalog-report.json
  - reports/unified-catalog-report.md

Each unified entry carries:
  - id, title, description, framework, category, useCase
  - sourcePath, integrations, triggerType, credentialsRequired
  - hasCodeNode, hasWebhook, riskLevel, status
  - origin                : "existing-library" | "generated-pack"
  - qualityScore          : 0–100, deterministic, review-prioritisation only
  - qualityFlags          : list of strings explaining each deduction
  - reviewStatus          : "needs-review" | "review-suggested" | "ok-for-import"

The quality score is **not** a correctness score. It is a deterministic,
heuristic score used to order workflows for human review.

Standard library only. Run from repo root:
    python tools/build_unified_catalog.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
MAIN_CATALOG = REPO_ROOT / "catalog" / "workflows.index.json"
GEN_CATALOG = REPO_ROOT / "catalog" / "generated-workflows.index.json"
UNIFIED_PATH = REPO_ROOT / "catalog" / "unified-workflows.index.json"
REPORT_JSON = REPO_ROOT / "reports" / "unified-catalog-report.json"
REPORT_MD = REPO_ROOT / "reports" / "unified-catalog-report.md"

REGULATED_CATEGORIES = {"healthcare-admin", "homecare-admin", "legal-admin", "finance-admin"}
KNOWN_CATEGORIES = {
    "sales", "marketing", "customer-support", "ecommerce", "healthcare-admin",
    "homecare-admin", "hr-recruiting", "finance-admin", "legal-admin",
    "education", "real-estate", "saas-ops", "devops", "data-engineering",
    "content-social", "it-ops-security", "project-management",
    "customer-success", "logistics-operations", "internal-tools", "ai-agents",
    "automation", "analytics", "api-webhooks", "communication",
    "data-automation", "data-integration", "data-transformation",
    "document-parsing", "document-processing", "ai-agents",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError):
        return None


def compute_quality(entry: dict[str, Any], origin: str) -> tuple[int, list[str]]:
    """Deterministic, simple, transparent. NOT a correctness score."""
    flags: list[str] = []
    score = 100

    description = (entry.get("description") or "").strip()
    if not description:
        score -= 8
        flags.append("missing-description")

    category = (entry.get("category") or "").strip()
    if not category or category.lower() in {"unknown", "uncategorised", "uncategorized"}:
        score -= 10
        flags.append("unknown-category")
    elif category not in KNOWN_CATEGORIES:
        score -= 4
        flags.append("non-standard-category")

    integrations = entry.get("integrations") or []
    if not integrations:
        score -= 6
        flags.append("no-integrations-detected")
    else:
        if any((not isinstance(i, str) or not i.strip() or i.strip().lower() == "unknown") for i in integrations):
            score -= 4
            flags.append("unknown-integration")

    risk = (entry.get("riskLevel") or "").lower()
    if risk == "high":
        score -= 12
        flags.append("risk-level-high")
    elif risk == "medium":
        score -= 5
        flags.append("risk-level-medium")
    elif risk in {"", "unknown"}:
        score -= 3
        flags.append("risk-level-unknown")

    if entry.get("hasCodeNode"):
        score -= 6
        flags.append("inline-code-node")
    if entry.get("hasWebhook"):
        score -= 4
        flags.append("webhook-trigger")

    status = (entry.get("status") or "").lower()
    if status in {"raw", "needs-review"}:
        score -= 6
        flags.append("unvalidated-status")
    elif status in {"broken", "deprecated"}:
        score -= 15
        flags.append(f"status-{status}")

    # Generated-pack specific: README presence is implied by source path layout.
    if origin == "generated-pack":
        source_path = entry.get("sourcePath") or ""
        readme_path = (REPO_ROOT / source_path).parent / "README.md" if source_path else None
        if readme_path is None or not readme_path.exists():
            score -= 8
            flags.append("missing-readme")
        # Healthcare/homecare/etc safety-note check
        if category in REGULATED_CATEGORIES and readme_path is not None and readme_path.exists():
            try:
                text = readme_path.read_text(encoding="utf-8")
                if "administrative operations only" not in text.lower():
                    score -= 10
                    flags.append("missing-safety-note-regulated")
            except (OSError, UnicodeDecodeError):
                pass
        # Setup notes are baked into our README template, but check anyway.
        if readme_path is not None and readme_path.exists():
            try:
                text = readme_path.read_text(encoding="utf-8")
                if "setup notes" not in text.lower() and "## Setup" not in text:
                    score -= 4
                    flags.append("missing-setup-notes")
            except (OSError, UnicodeDecodeError):
                pass
        # Unvalidated by definition until imported into n8n.
        score -= 4
        flags.append("not-behaviorally-validated")

    if score < 0:
        score = 0
    return score, flags


def review_status_from_score(score: int, flags: list[str]) -> str:
    if any(f.startswith("status-broken") or f.startswith("status-deprecated") for f in flags):
        return "needs-review"
    if score < 60:
        return "needs-review"
    if score < 80:
        return "review-suggested"
    return "ok-for-import"


def normalize_entry(entry: dict[str, Any], origin: str) -> dict[str, Any]:
    """Make a uniformly-shaped entry from either catalog."""
    # Main catalog (from audit) may not have description / useCase / testedWith / notes.
    title = entry.get("title") or entry.get("name") or ""
    description = entry.get("description") or ""
    use_case = entry.get("useCase") or entry.get("use_case") or ""
    if origin == "existing-library" and not description and use_case:
        description = use_case

    out = {
        "id": entry.get("id"),
        "title": title,
        "description": description,
        "framework": entry.get("framework") or "unknown",
        "category": entry.get("category") or "",
        "useCase": use_case,
        "sourcePath": entry.get("sourcePath") or "",
        "integrations": list(entry.get("integrations") or []),
        "triggerType": entry.get("triggerType") or "unknown",
        "credentialsRequired": list(entry.get("credentialsRequired") or []),
        "hasCodeNode": bool(entry.get("hasCodeNode")),
        "hasWebhook": bool(entry.get("hasWebhook")),
        "riskLevel": entry.get("riskLevel") or "unknown",
        "status": entry.get("status") or "indexed",
        "origin": origin,
    }
    score, flags = compute_quality(out, origin)
    out["qualityScore"] = score
    out["qualityFlags"] = flags
    out["reviewStatus"] = review_status_from_score(score, flags)
    return out


def build() -> dict[str, Any]:
    main_doc = safe_load(MAIN_CATALOG) or {"entries": []}
    gen_doc = safe_load(GEN_CATALOG) or {"entries": []}

    main_entries = main_doc.get("entries") or []
    gen_entries = gen_doc.get("entries") or []

    unified: list[dict[str, Any]] = []

    # Track generated source paths so we can prefer the generated-pack entry
    # if both catalogs reference the same workflow file.
    gen_paths: set[str] = set()
    for entry in gen_entries:
        normalized = normalize_entry(entry, "generated-pack")
        gen_paths.add(normalized["sourcePath"])
        unified.append(normalized)

    skipped_dupes_from_main = 0
    for entry in main_entries:
        sp = entry.get("sourcePath") or ""
        if sp in gen_paths:
            skipped_dupes_from_main += 1
            continue
        unified.append(normalize_entry(entry, "existing-library"))

    # Sort: needs-review first, then by ascending qualityScore (worst first),
    # so reviewers see the lowest-quality entries first.
    review_order = {"needs-review": 0, "review-suggested": 1, "ok-for-import": 2}
    unified.sort(key=lambda e: (review_order.get(e["reviewStatus"], 9), e["qualityScore"], e["origin"], e["title"]))

    # Aggregate stats
    origin_counter = Counter(e["origin"] for e in unified)
    framework_counter = Counter(e["framework"] for e in unified)
    category_counter = Counter(e["category"] or "(blank)" for e in unified)
    risk_counter = Counter(e["riskLevel"] for e in unified)
    review_counter = Counter(e["reviewStatus"] for e in unified)
    trigger_counter = Counter(e["triggerType"] for e in unified)

    scores = [e["qualityScore"] for e in unified]
    score_summary = {
        "min": min(scores) if scores else None,
        "max": max(scores) if scores else None,
        "avg": round(sum(scores) / len(scores), 2) if scores else None,
        "below60": sum(1 for s in scores if s < 60),
        "below80": sum(1 for s in scores if s < 80),
    }

    return {
        "generatedAt": now_iso(),
        "sources": {
            "main": str(MAIN_CATALOG.relative_to(REPO_ROOT)).replace("\\", "/"),
            "generated": str(GEN_CATALOG.relative_to(REPO_ROOT)).replace("\\", "/"),
            "mainCount": len(main_entries),
            "generatedCount": len(gen_entries),
            "duplicatesSkipped": skipped_dupes_from_main,
        },
        "summary": {
            "count": len(unified),
            "origins": dict(origin_counter),
            "frameworks": dict(framework_counter),
            "topCategories": dict(category_counter.most_common(15)),
            "risks": dict(risk_counter),
            "reviewStatus": dict(review_counter),
            "triggers": dict(trigger_counter),
            "qualityScore": score_summary,
        },
        "entries": unified,
    }


def write_outputs(result: dict[str, Any]) -> None:
    UNIFIED_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)

    # The catalog file: entries + light header.
    UNIFIED_PATH.write_text(
        json.dumps(
            {
                "generatedAt": result["generatedAt"],
                "schema": "schemas/workflow-metadata.schema.json",
                "extension": "unified-with-origin-and-quality",
                "count": result["summary"]["count"],
                "entries": result["entries"],
            },
            indent=2,
            sort_keys=False,
        )
        + "\n",
        encoding="utf-8",
    )

    # The report JSON: summary + top-N preview, no full entries (avoid bloat).
    preview = result["entries"][:50]
    report = {
        "generatedAt": result["generatedAt"],
        "sources": result["sources"],
        "summary": result["summary"],
        "previewLowestQuality": [
            {
                "id": e["id"],
                "title": e["title"],
                "category": e["category"],
                "origin": e["origin"],
                "qualityScore": e["qualityScore"],
                "reviewStatus": e["reviewStatus"],
                "qualityFlags": e["qualityFlags"],
                "sourcePath": e["sourcePath"],
            }
            for e in preview
        ],
    }
    REPORT_JSON.write_text(
        json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )

    # Markdown report
    s = result["summary"]
    lines: list[str] = []
    lines.append("# Unified Catalog Report")
    lines.append("")
    lines.append(f"_Generated: {result['generatedAt']}_")
    lines.append("")
    lines.append("Merged catalog combining the repository-wide audit catalog and the")
    lines.append("generated-pack catalog. The quality score is a deterministic")
    lines.append("**review-prioritisation** score (0–100). It is not a correctness score.")
    lines.append("")
    lines.append("## Sources")
    lines.append("")
    lines.append(f"- main: `{result['sources']['main']}` ({result['sources']['mainCount']} entries)")
    lines.append(f"- generated: `{result['sources']['generated']}` ({result['sources']['generatedCount']} entries)")
    lines.append(f"- duplicates skipped from main (same sourcePath as generated): {result['sources']['duplicatesSkipped']}")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Total unified entries: **{s['count']}**")
    lines.append(f"- Origins: {s['origins']}")
    lines.append(f"- Frameworks: {s['frameworks']}")
    lines.append(f"- Triggers: {s['triggers']}")
    lines.append(f"- Risk levels: {s['risks']}")
    lines.append(f"- Review status: {s['reviewStatus']}")
    lines.append(f"- Quality score: {s['qualityScore']}")
    lines.append("")
    lines.append("## Top categories")
    lines.append("")
    lines.append("| Category | Count |")
    lines.append("|---|---:|")
    for cat, count in s["topCategories"].items():
        lines.append(f"| `{cat}` | {count} |")
    lines.append("")
    lines.append("## Lowest-quality preview (first 50)")
    lines.append("")
    lines.append("| Score | Review | Origin | Category | Title | Flags |")
    lines.append("|---:|---|---|---|---|---|")
    for e in result["entries"][:50]:
        flags = ", ".join(e["qualityFlags"])
        title = (e["title"] or "")[:60].replace("|", "\\|")
        cat = (e["category"] or "")[:30]
        lines.append(f"| {e['qualityScore']} | {e['reviewStatus']} | {e['origin']} | `{cat}` | {title} | {flags} |")
    lines.append("")
    lines.append("## Notes on the score")
    lines.append("")
    lines.append("- The score starts at 100 and subtracts points for missing description,")
    lines.append("  unknown category/integration, high/medium risk, code/webhook nodes,")
    lines.append("  unvalidated status, missing README/setup-notes/safety-note (generated"
                 " pack), and explicit broken/deprecated status.")
    lines.append("- A high score does **not** mean the workflow is correct or production-ready.")
    lines.append("- A low score does **not** mean the workflow is broken. It means a human")
    lines.append("  should look at it first.")
    lines.append("")
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    result = build()
    write_outputs(result)
    s = result["summary"]
    print(
        f"[unified] entries={s['count']} origins={s['origins']} "
        f"review={s['reviewStatus']} avg_quality={s['qualityScore']['avg']}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
