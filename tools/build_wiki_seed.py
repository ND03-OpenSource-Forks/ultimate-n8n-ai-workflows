#!/usr/bin/env python3
"""
build_wiki_seed.py
==================

Generate **seed notes** for the LLM wiki from the unified catalog. The output
goes under `wiki/generated/` and is clearly marked as machine-generated review
material — it is not promoted into the curated wiki sections.

Outputs:
  - wiki/generated/category-summary.md
  - wiki/generated/integration-summary.md
  - wiki/generated/trigger-patterns.md
  - wiki/generated/risk-review-queue.md
  - wiki/generated/prompt-patterns.md

This tool never overwrites hand-written wiki content (everything outside
`wiki/generated/` is left alone).

Standard library only.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
UNIFIED_PATH = REPO_ROOT / "catalog" / "unified-workflows.index.json"
WIKI_GEN = REPO_ROOT / "wiki" / "generated"

HEADER = (
    "<!--\n"
    "Generated seed notes for human review. Not automatically promoted rules.\n"
    "Produced by tools/build_wiki_seed.py from catalog/unified-workflows.index.json.\n"
    "-->\n"
)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_unified() -> list[dict[str, Any]]:
    if not UNIFIED_PATH.exists():
        return []
    try:
        doc = json.loads(UNIFIED_PATH.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError):
        return []
    return doc.get("entries") or []


def write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def build_category_summary(entries: list[dict[str, Any]]) -> str:
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        by_cat[e.get("category") or "(blank)"].append(e)

    lines: list[str] = [HEADER]
    lines.append("# Category Summary (Seed)")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_  ")
    lines.append(f"_Source: `catalog/unified-workflows.index.json` ({len(entries)} entries)_")
    lines.append("")
    lines.append("This is a **review-ready overview** of categories detected in the unified catalog. "
                 "It is generated; the curated patterns under `wiki/patterns/` are not modified.")
    lines.append("")
    lines.append("| Category | Count | Top integrations | Triggers | Risk dist |")
    lines.append("|---|---:|---|---|---|")
    for cat, members in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        integ_counter: Counter[str] = Counter()
        trigger_counter: Counter[str] = Counter()
        risk_counter: Counter[str] = Counter()
        for m in members:
            for i in m.get("integrations") or []:
                integ_counter[i] += 1
            trigger_counter[m.get("triggerType") or "unknown"] += 1
            risk_counter[m.get("riskLevel") or "unknown"] += 1
        top_integ = ", ".join(f"`{i}`({c})" for i, c in integ_counter.most_common(5)) or "(none)"
        trig = ", ".join(f"`{k}`({v})" for k, v in trigger_counter.most_common())
        risk = ", ".join(f"`{k}`({v})" for k, v in risk_counter.most_common())
        lines.append(f"| `{cat}` | {len(members)} | {top_integ} | {trig} | {risk} |")
    lines.append("")
    return "\n".join(lines) + "\n"


def build_integration_summary(entries: list[dict[str, Any]]) -> str:
    integ_counter: Counter[str] = Counter()
    integ_categories: dict[str, Counter[str]] = defaultdict(Counter)
    for e in entries:
        cat = e.get("category") or "(blank)"
        for i in e.get("integrations") or []:
            integ_counter[i] += 1
            integ_categories[i][cat] += 1

    lines: list[str] = [HEADER]
    lines.append("# Integration Summary (Seed)")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_")
    lines.append("")
    lines.append("Top integration labels in the unified catalog. The categories listed are where "
                 "each label most often appears; this is a hint for which curated `wiki/integrations/` "
                 "playbook would benefit most from being written next.")
    lines.append("")
    lines.append("| Integration | Workflows | Top categories |")
    lines.append("|---|---:|---|")
    for integ, count in integ_counter.most_common(50):
        cats = ", ".join(f"`{c}`({n})" for c, n in integ_categories[integ].most_common(3))
        lines.append(f"| `{integ}` | {count} | {cats} |")
    lines.append("")
    return "\n".join(lines) + "\n"


def build_trigger_patterns(entries: list[dict[str, Any]]) -> str:
    trigger_counter: Counter[str] = Counter()
    trigger_categories: dict[str, Counter[str]] = defaultdict(Counter)
    for e in entries:
        t = e.get("triggerType") or "unknown"
        trigger_counter[t] += 1
        trigger_categories[t][e.get("category") or "(blank)"] += 1

    lines: list[str] = [HEADER]
    lines.append("# Trigger Patterns (Seed)")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_")
    lines.append("")
    lines.append("Distribution of trigger types in the unified catalog and where each is most common.")
    lines.append("")
    lines.append("| Trigger | Workflows | Top categories |")
    lines.append("|---|---:|---|")
    for t, count in trigger_counter.most_common():
        cats = ", ".join(f"`{c}`({n})" for c, n in trigger_categories[t].most_common(5))
        lines.append(f"| `{t}` | {count} | {cats} |")
    lines.append("")
    lines.append("Use this as input when deciding which trigger patterns to document next under "
                 "`wiki/patterns/`. Heavy webhook usage suggests prioritising the **idempotent "
                 "webhook ingress** pattern; heavy cron usage suggests prioritising **bounded retry "
                 "with backoff** and digest-style aggregation patterns.")
    lines.append("")
    return "\n".join(lines) + "\n"


def build_risk_review_queue(entries: list[dict[str, Any]]) -> str:
    high_risk = [e for e in entries if (e.get("riskLevel") or "").lower() == "high"]
    high_risk.sort(key=lambda e: (e.get("qualityScore", 100), e.get("title") or ""))

    lines: list[str] = [HEADER]
    lines.append("# Risk Review Queue (Seed)")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_")
    lines.append("")
    lines.append(f"Total high-risk workflows in the unified catalog: **{len(high_risk)}**.")
    lines.append("")
    lines.append("Each entry below should be paired with a repair proposal from "
                 "`reports/repair-proposals.json`. This file is a generated queue, not a curated list.")
    lines.append("")
    lines.append("| Score | Origin | Category | Title | Source |")
    lines.append("|---:|---|---|---|---|")
    for e in high_risk[:200]:
        title = (e.get("title") or "")[:60].replace("|", "\\|")
        src = (e.get("sourcePath") or "")[:80]
        lines.append(
            f"| {e.get('qualityScore', '')} | {e.get('origin', '')} | "
            f"`{e.get('category', '')}` | {title} | `{src}` |"
        )
    if len(high_risk) > 200:
        lines.append(f"\n_…and {len(high_risk) - 200} more high-risk entries not shown._")
    lines.append("")
    return "\n".join(lines) + "\n"


def build_prompt_patterns(entries: list[dict[str, Any]]) -> str:
    # Surface common (category, trigger) pairings as anchor patterns for the
    # future LLM-backed prompt-to-workflow generator.
    pair_counter: Counter[tuple[str, str]] = Counter()
    for e in entries:
        cat = e.get("category") or "(blank)"
        trig = e.get("triggerType") or "unknown"
        pair_counter[(cat, trig)] += 1

    lines: list[str] = [HEADER]
    lines.append("# Prompt Patterns (Seed)")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_")
    lines.append("")
    lines.append("Most common `(category, trigger)` shapes seen in the unified catalog. The future "
                 "prompt-to-workflow generator can use these as anchor templates: a user prompt "
                 "classified into one of these shapes already has a strong corpus to retrieve from.")
    lines.append("")
    lines.append("| Category | Trigger | Workflows |")
    lines.append("|---|---|---:|")
    for (cat, trig), count in pair_counter.most_common(60):
        lines.append(f"| `{cat}` | `{trig}` | {count} |")
    lines.append("")
    lines.append("This is **not** a learned model. The LLM Wiki self-improvement loop is not active "
                 "yet — see `docs/self-improvement.md` for the planned process.")
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    entries = load_unified()
    if not entries:
        print("[wiki-seed] no entries to summarize", file=sys.stderr)
        return 1

    write(WIKI_GEN / "category-summary.md", build_category_summary(entries))
    write(WIKI_GEN / "integration-summary.md", build_integration_summary(entries))
    write(WIKI_GEN / "trigger-patterns.md", build_trigger_patterns(entries))
    write(WIKI_GEN / "risk-review-queue.md", build_risk_review_queue(entries))
    write(WIKI_GEN / "prompt-patterns.md", build_prompt_patterns(entries))

    # Small index for the wiki/generated/ folder.
    write(
        WIKI_GEN / "README.md",
        (
            "<!--\n"
            "This folder contains machine-generated seed notes built from the unified catalog.\n"
            "It is not a curated wiki section. Do not link to these files as authoritative.\n"
            "-->\n"
            "# Generated Wiki Seed\n\n"
            "Files in this folder are **generated seed notes for human review. Not automatically "
            "promoted rules.**\n\n"
            "- `category-summary.md`     — per-category counts, integrations, triggers, risk\n"
            "- `integration-summary.md`  — top integrations and where they appear\n"
            "- `trigger-patterns.md`     — trigger-type distribution by category\n"
            "- `risk-review-queue.md`    — high-risk entries ordered by quality score\n"
            "- `prompt-patterns.md`      — (category, trigger) anchor shapes for future "
            "prompt-to-workflow work\n\n"
            "The curated wiki sections under `wiki/patterns/`, `wiki/integrations/`, "
            "`wiki/repair-rules/`, `wiki/failure-cases/`, and `wiki/framework-guides/` are unchanged "
            "by this tool.\n"
        ),
    )

    print(f"[wiki-seed] wrote 5 seed files under {WIKI_GEN.relative_to(REPO_ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
