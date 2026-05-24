#!/usr/bin/env python3
"""
analyze_duplicates.py
=====================

Read-only duplicate and similarity analyzer.

Inputs:
  - reports/workflow-audit.json (for exact-content duplicate groups by hash)
  - catalog/unified-workflows.index.json (for title/integration similarity)
  - catalog/generated-workflows.index.json (for generated-pack slug/ID dedupe)

Outputs:
  - reports/duplicates-report.json
  - reports/duplicates-report.md

This tool **never deletes** anything. Each cluster carries a recommendation:
  - keep                : keep both
  - review              : look at it, decide manually
  - candidate-for-dedupe: strong duplicate signal, still review before removal

Standard library only.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
AUDIT_JSON = REPO_ROOT / "reports" / "workflow-audit.json"
UNIFIED_PATH = REPO_ROOT / "catalog" / "unified-workflows.index.json"
GEN_CATALOG = REPO_ROOT / "catalog" / "generated-workflows.index.json"
REPORT_JSON = REPO_ROOT / "reports" / "duplicates-report.json"
REPORT_MD = REPO_ROOT / "reports" / "duplicates-report.md"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_load(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError):
        return None


def normalize_title(t: str) -> str:
    t = (t or "").lower()
    t = re.sub(r"\(template\)$", "", t).strip()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t


# ---------------------------------------------------------------------------
# 1. Exact content duplicates (from audit hash groups)
# ---------------------------------------------------------------------------


def collect_exact_dupes(audit_doc: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(audit_doc, dict):
        return []
    summary = audit_doc.get("summary") or {}
    sample = audit_doc.get("duplicateGroupsSample") or []
    clusters: list[dict[str, Any]] = []
    for group in sample:
        paths = group.get("paths") or []
        if len(paths) < 2:
            continue
        # Any path inside the generated pack disqualifies a strong-dupe recommendation;
        # generated entries are intentional siblings, not accidental duplicates.
        involves_generated = any("workflows/generated/" in p for p in paths)
        rec = "candidate-for-dedupe" if not involves_generated else "review"
        clusters.append({
            "kind": "exact-content",
            "sha256": group.get("sha256"),
            "size": len(paths),
            "paths": paths,
            "involvesGenerated": involves_generated,
            "recommendation": rec,
        })
    return clusters, summary.get("duplicateGroups", 0)


# ---------------------------------------------------------------------------
# 2. Title similarity in the unified catalog
# ---------------------------------------------------------------------------


def collect_title_clusters(unified_doc: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(unified_doc, dict):
        return []
    entries = unified_doc.get("entries") or []
    by_title: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        norm = normalize_title(e.get("title") or "")
        if not norm:
            continue
        by_title[norm].append(e)

    clusters: list[dict[str, Any]] = []
    for norm, members in by_title.items():
        if len(members) < 2:
            continue
        # Skip the obvious benign case: identical title used across generated-pack
        # categories (e.g. "Lead Intake Router (Template)" in sales and real-estate)
        # — those are intentional templates per category. Mark them 'keep'.
        origins = {m.get("origin") for m in members}
        if origins == {"generated-pack"}:
            recommendation = "keep"
        elif origins == {"existing-library"}:
            recommendation = "candidate-for-dedupe" if len(members) >= 3 else "review"
        else:
            recommendation = "review"
        clusters.append({
            "kind": "title-similarity",
            "normalizedTitle": norm,
            "size": len(members),
            "origins": list(origins),
            "members": [
                {
                    "id": m.get("id"),
                    "title": m.get("title"),
                    "category": m.get("category"),
                    "origin": m.get("origin"),
                    "sourcePath": m.get("sourcePath"),
                }
                for m in members
            ],
            "recommendation": recommendation,
        })
    clusters.sort(key=lambda c: (-c["size"], c["normalizedTitle"]))
    return clusters


# ---------------------------------------------------------------------------
# 3. Generated-pack slug/ID dedupe
# ---------------------------------------------------------------------------


def collect_generated_pack_duplicates(gen_doc: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(gen_doc, dict):
        return {"checked": False}
    entries = gen_doc.get("entries") or []
    id_counts = Counter()
    slug_counts: Counter[str] = Counter()
    for e in entries:
        wid = e.get("id")
        if isinstance(wid, str):
            id_counts[wid] += 1
        sp = e.get("sourcePath") or ""
        # Slug = workflow folder name
        parts = sp.split("/")
        if len(parts) >= 2:
            slug_counts[parts[-2]] += 1
    duplicate_ids = [k for k, v in id_counts.items() if v > 1]
    duplicate_slugs = [k for k, v in slug_counts.items() if v > 1]
    return {
        "checked": True,
        "entries": len(entries),
        "duplicateIds": duplicate_ids,
        "duplicateSlugs": duplicate_slugs,
    }


# ---------------------------------------------------------------------------
# Build report
# ---------------------------------------------------------------------------


def build_report() -> dict[str, Any]:
    audit_doc = safe_load(AUDIT_JSON)
    unified_doc = safe_load(UNIFIED_PATH)
    gen_doc = safe_load(GEN_CATALOG)

    exact, audit_total_groups = collect_exact_dupes(audit_doc)
    title_clusters = collect_title_clusters(unified_doc)
    gen_check = collect_generated_pack_duplicates(gen_doc)

    candidate = sum(1 for c in exact + title_clusters if c.get("recommendation") == "candidate-for-dedupe")
    review = sum(1 for c in exact + title_clusters if c.get("recommendation") == "review")
    keep = sum(1 for c in exact + title_clusters if c.get("recommendation") == "keep")

    return {
        "generatedAt": now_iso(),
        "inputs": {
            "audit": str(AUDIT_JSON.relative_to(REPO_ROOT)).replace("\\", "/"),
            "unified": str(UNIFIED_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
            "generatedCatalog": str(GEN_CATALOG.relative_to(REPO_ROOT)).replace("\\", "/"),
        },
        "summary": {
            "auditDuplicateGroupsReported": audit_total_groups,
            "exactClustersInReport": len(exact),
            "titleClusters": len(title_clusters),
            "generatedPackDuplicateIds": len(gen_check.get("duplicateIds", []) or []),
            "generatedPackDuplicateSlugs": len(gen_check.get("duplicateSlugs", []) or []),
            "recommendations": {
                "candidate-for-dedupe": candidate,
                "review": review,
                "keep": keep,
            },
        },
        "exactContentClusters": exact,
        "titleSimilarityClusters": title_clusters[:200],
        "generatedPackCheck": gen_check,
        "notes": [
            "This tool never deletes files.",
            "Exact-content clusters use SHA-256 hashes recorded by the audit tool.",
            "Title clusters use a normalized-title heuristic; they are review hints, not certainty.",
            "Clusters in which every member is from the generated pack are marked 'keep' by design.",
        ],
    }


def render_md(payload: dict[str, Any]) -> str:
    s = payload["summary"]
    lines: list[str] = []
    lines.append("# Duplicate / Similarity Report")
    lines.append("")
    lines.append(f"_Generated: {payload['generatedAt']}_")
    lines.append("")
    lines.append("This is a **read-only** report. No files were modified.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Audit-reported exact-content groups (full set): {s['auditDuplicateGroupsReported']}")
    lines.append(f"- Exact-content clusters in this report: {s['exactClustersInReport']}")
    lines.append(f"- Title-similarity clusters: {s['titleClusters']}")
    lines.append(f"- Generated pack duplicate IDs: {s['generatedPackDuplicateIds']}")
    lines.append(f"- Generated pack duplicate slugs: {s['generatedPackDuplicateSlugs']}")
    lines.append("")
    lines.append("Recommendations:")
    for k, v in s["recommendations"].items():
        lines.append(f"- `{k}`: {v}")
    lines.append("")
    lines.append("## Top exact-content clusters (audit sample)")
    lines.append("")
    if payload["exactContentClusters"]:
        for c in payload["exactContentClusters"][:25]:
            lines.append(f"- size={c['size']}  rec=`{c['recommendation']}`  sha=`{(c.get('sha256') or '')[:12]}`")
            for p in c["paths"][:5]:
                lines.append(f"  - `{p}`")
            if len(c["paths"]) > 5:
                lines.append(f"  - ...and {len(c['paths']) - 5} more")
    else:
        lines.append("_No exact-content clusters in audit sample._")
    lines.append("")
    lines.append("## Top title-similarity clusters")
    lines.append("")
    if payload["titleSimilarityClusters"]:
        lines.append("| Size | Rec | Origins | Normalized title |")
        lines.append("|---:|---|---|---|")
        for c in payload["titleSimilarityClusters"][:25]:
            lines.append(
                f"| {c['size']} | `{c['recommendation']}` | "
                f"{', '.join(c['origins'])} | {c['normalizedTitle']} |"
            )
    else:
        lines.append("_No title-similarity clusters._")
    lines.append("")
    lines.append("## Generated pack integrity")
    lines.append("")
    g = payload["generatedPackCheck"]
    if g.get("checked"):
        lines.append(f"- entries: {g['entries']}")
        lines.append(f"- duplicate IDs: {g['duplicateIds']}")
        lines.append(f"- duplicate slugs: {g['duplicateSlugs']}")
    else:
        lines.append("_Generated catalog not available._")
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    for n in payload["notes"]:
        lines.append(f"- {n}")
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    payload = build_report()
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    REPORT_MD.write_text(render_md(payload), encoding="utf-8")
    s = payload["summary"]
    print(
        f"[duplicates] exact_in_report={s['exactClustersInReport']} "
        f"title_clusters={s['titleClusters']} "
        f"gen_dup_ids={s['generatedPackDuplicateIds']} "
        f"gen_dup_slugs={s['generatedPackDuplicateSlugs']}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
