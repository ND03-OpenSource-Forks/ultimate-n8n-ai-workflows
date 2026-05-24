#!/usr/bin/env python3
"""
search_workflows.py
===================

CLI search over `catalog/unified-workflows.index.json`.

Examples:
    python tools/search_workflows.py --query "lead qualification"
    python tools/search_workflows.py --category sales --integration slack --top 10
    python tools/search_workflows.py --risk high --origin existing-library
    python tools/search_workflows.py --query "ticket" --json

Standard library only. No external packages required.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
UNIFIED_PATH = REPO_ROOT / "catalog" / "unified-workflows.index.json"


def load_catalog() -> list[dict[str, Any]]:
    if not UNIFIED_PATH.exists():
        print(
            f"[search] missing {UNIFIED_PATH.relative_to(REPO_ROOT)} — "
            "run `python tools/build_unified_catalog.py` first",
            file=sys.stderr,
        )
        return []
    try:
        doc = json.loads(UNIFIED_PATH.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        print(f"[search] could not parse unified catalog: {e}", file=sys.stderr)
        return []
    entries = doc.get("entries")
    if not isinstance(entries, list):
        return []
    return entries


def tokenize(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]


def entry_text(entry: dict[str, Any]) -> str:
    parts: list[str] = [
        entry.get("title") or "",
        entry.get("description") or "",
        entry.get("useCase") or "",
        entry.get("category") or "",
        entry.get("sourcePath") or "",
        " ".join(entry.get("integrations") or []),
        " ".join(entry.get("credentialsRequired") or []),
        " ".join(entry.get("qualityFlags") or []),
    ]
    return " ".join(p for p in parts if p).lower()


def score_match(entry: dict[str, Any], query_tokens: list[str]) -> int:
    if not query_tokens:
        return 0
    haystack = entry_text(entry)
    score = 0
    for tok in query_tokens:
        if not tok:
            continue
        occurrences = haystack.count(tok)
        if occurrences == 0:
            return -1  # missing required token excludes the entry
        score += occurrences
        # Title hits are weighted higher.
        if tok in (entry.get("title") or "").lower():
            score += 5
        if tok in (entry.get("category") or "").lower():
            score += 3
    return score


def filter_entries(
    entries: list[dict[str, Any]],
    query: str | None,
    category: str | None,
    integration: str | None,
    framework: str | None,
    risk: str | None,
    origin: str | None,
    trigger: str | None,
    review_status: str | None,
) -> list[tuple[int, dict[str, Any]]]:
    query_tokens = tokenize(query) if query else []
    out: list[tuple[int, dict[str, Any]]] = []
    for e in entries:
        if category and (e.get("category") or "").lower() != category.lower():
            continue
        if framework and (e.get("framework") or "").lower() != framework.lower():
            continue
        if risk and (e.get("riskLevel") or "").lower() != risk.lower():
            continue
        if origin and (e.get("origin") or "").lower() != origin.lower():
            continue
        if trigger and (e.get("triggerType") or "").lower() != trigger.lower():
            continue
        if review_status and (e.get("reviewStatus") or "").lower() != review_status.lower():
            continue
        if integration:
            integ_l = integration.lower()
            if not any(integ_l == (i or "").lower() or integ_l in (i or "").lower() for i in (e.get("integrations") or [])):
                continue
        if query_tokens:
            s = score_match(e, query_tokens)
            if s < 0:
                continue
            out.append((s, e))
        else:
            # No query → sort by review priority (lowest quality first).
            out.append((-e.get("qualityScore", 0), e))
    return out


def format_human(results: list[tuple[int, dict[str, Any]]], top: int) -> str:
    if not results:
        return "(no results)\n"
    lines: list[str] = []
    lines.append(f"Found {len(results)} match(es). Showing top {min(top, len(results))}.\n")
    for rank, (score, e) in enumerate(results[:top], start=1):
        title = e.get("title") or "(untitled)"
        lines.append(f"#{rank}  score={score}  quality={e.get('qualityScore')}  review={e.get('reviewStatus')}")
        lines.append(f"     title       : {title}")
        lines.append(f"     id          : {e.get('id')}")
        lines.append(f"     origin      : {e.get('origin')}")
        lines.append(f"     framework   : {e.get('framework')}")
        lines.append(f"     category    : {e.get('category')}")
        lines.append(f"     trigger     : {e.get('triggerType')}")
        lines.append(f"     integrations: {', '.join(e.get('integrations') or []) or '(none)'}")
        lines.append(f"     riskLevel   : {e.get('riskLevel')}")
        lines.append(f"     sourcePath  : {e.get('sourcePath')}")
        flags = e.get("qualityFlags") or []
        if flags:
            lines.append(f"     flags       : {', '.join(flags)}")
        desc = (e.get("description") or "").strip()
        if desc:
            short = desc if len(desc) <= 220 else desc[:217] + "..."
            lines.append(f"     description : {short}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Search the unified workflow catalog.")
    p.add_argument("--query", "-q", help="Keyword query (all tokens must appear).")
    p.add_argument("--category", "-c", help="Filter by exact category.")
    p.add_argument("--integration", "-i", help="Filter by integration (substring ok).")
    p.add_argument("--framework", "-f", help="Filter by framework (e.g. n8n).")
    p.add_argument("--risk", "-r", choices=["low", "medium", "high", "unknown"], help="Filter by risk level.")
    p.add_argument("--origin", "-o", choices=["existing-library", "generated-pack"], help="Filter by origin.")
    p.add_argument("--trigger", "-t", help="Filter by trigger type (webhook, cron, manual, ...).")
    p.add_argument("--review", help="Filter by reviewStatus (needs-review, review-suggested, ok-for-import).")
    p.add_argument("--top", type=int, default=20, help="Max results to show (default: 20).")
    p.add_argument("--json", action="store_true", help="Emit JSON instead of human output.")
    args = p.parse_args(argv)

    entries = load_catalog()
    results = filter_entries(
        entries,
        query=args.query,
        category=args.category,
        integration=args.integration,
        framework=args.framework,
        risk=args.risk,
        origin=args.origin,
        trigger=args.trigger,
        review_status=args.review,
    )
    # Sort: higher match score first, then higher quality.
    results.sort(key=lambda t: (-t[0], -t[1].get("qualityScore", 0)))
    top_n = max(1, args.top)

    if args.json:
        payload = {
            "query": {
                "query": args.query, "category": args.category, "integration": args.integration,
                "framework": args.framework, "risk": args.risk, "origin": args.origin,
                "trigger": args.trigger, "review": args.review, "top": top_n,
            },
            "matchCount": len(results),
            "shown": min(top_n, len(results)),
            "results": [
                {
                    "rank": rank,
                    "matchScore": score,
                    "id": e.get("id"),
                    "title": e.get("title"),
                    "description": e.get("description"),
                    "framework": e.get("framework"),
                    "category": e.get("category"),
                    "origin": e.get("origin"),
                    "sourcePath": e.get("sourcePath"),
                    "integrations": e.get("integrations"),
                    "triggerType": e.get("triggerType"),
                    "credentialsRequired": e.get("credentialsRequired"),
                    "riskLevel": e.get("riskLevel"),
                    "qualityScore": e.get("qualityScore"),
                    "qualityFlags": e.get("qualityFlags"),
                    "reviewStatus": e.get("reviewStatus"),
                }
                for rank, (score, e) in enumerate(results[:top_n], start=1)
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        sys.stdout.write(format_human(results, top_n))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
