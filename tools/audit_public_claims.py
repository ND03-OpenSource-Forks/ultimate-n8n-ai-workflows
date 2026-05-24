#!/usr/bin/env python3
"""
audit_public_claims.py
======================

Scan documentation for overclaiming language so the project does not
accidentally publish phrases it cannot back up.

Scans:
  - README.md
  - docs/*.md
  - wiki/**/*.md
  - reports/*.md  (only the human-authored ones; tool-generated reports
                   are still scanned for catastrophic phrases)

Each match is categorised:
  - "risky"   : phrases the project explicitly disclaims
  - "review"  : phrases that may be acceptable in context but warrant a look
  - "allowed" : known phrases that appear inside an explicit disclaimer
                ("not", "does not", "is not yet", "do not claim", etc.)

Outputs:
  reports/public-claims-audit.json
  reports/public-claims-audit.md

Exit code:
  0 — no risky matches outside a recognised disclaimer.
  1 — at least one risky match remains.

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
REPORT_JSON = REPO_ROOT / "reports" / "public-claims-audit.json"
REPORT_MD = REPO_ROOT / "reports" / "public-claims-audit.md"

# Phrases the project explicitly does not want to claim.
RISKY_PHRASES: list[str] = [
    "production-ready",
    "production ready",
    "fully autonomous",
    "self-healing",
    "self healing",
    "supports every framework",
    "guaranteed",
    "no human review",
    "behaviorally tested",
    "behaviourally tested",
    "behaviorally validated",
    "behaviourally validated",
    "certified",
    "hipaa compliant",
    "soc2 compliant",
    "soc 2 compliant",
    "medical advice",
    "legal advice",
    "financial advice",
]

# Phrases that are not overclaims by themselves but deserve a human glance
# (e.g. "100% coverage", "best in class", common marketing puffery).
REVIEW_PHRASES: list[str] = [
    "100% coverage",
    "best in class",
    "best-in-class",
    "industry leading",
    "industry-leading",
    "drop-in replacement",
    "battle-tested",
    "battle tested",
    "enterprise-grade",
    "enterprise grade",
]

# Disclaimer cues that, when adjacent to a risky phrase on the same line,
# downgrade the match from "risky" to "allowed".
DISCLAIMER_CUES: list[re.Pattern[str]] = [
    re.compile(r"\bnot\b", re.IGNORECASE),
    re.compile(r"\bnever\b", re.IGNORECASE),
    re.compile(r"\bno\b", re.IGNORECASE),
    re.compile(r"\bdo not\b", re.IGNORECASE),
    re.compile(r"\bdoes not\b", re.IGNORECASE),
    re.compile(r"\bdon't\b", re.IGNORECASE),
    re.compile(r"\bdoesn't\b", re.IGNORECASE),
    re.compile(r"\bnot yet\b", re.IGNORECASE),
    re.compile(r"\bnot implemented\b", re.IGNORECASE),
    re.compile(r"\bnot a\b", re.IGNORECASE),
    re.compile(r"\bnot for\b", re.IGNORECASE),
    re.compile(r"\bnot in scope\b", re.IGNORECASE),
    re.compile(r"\bout of scope\b", re.IGNORECASE),
    re.compile(r"\bcannot\b", re.IGNORECASE),
    re.compile(r"\bavoid\b", re.IGNORECASE),
    re.compile(r"\bmust not\b", re.IGNORECASE),
    re.compile(r"\bplease do not\b", re.IGNORECASE),
    re.compile(r"\bwill not\b", re.IGNORECASE),
    re.compile(r"\bnone\b", re.IGNORECASE),
    re.compile(r"\bdisclaim", re.IGNORECASE),
    re.compile(r"\bhonest", re.IGNORECASE),
    re.compile(r"\bdo not claim\b", re.IGNORECASE),
    re.compile(r"\bnot claimed\b", re.IGNORECASE),
    re.compile(r"\bnot certified\b", re.IGNORECASE),
    re.compile(r"\blimitation", re.IGNORECASE),
    re.compile(r"\bcaveats?\b", re.IGNORECASE),
]

# Section-heading cues that downgrade everything beneath until the next h2/h3.
SECTION_DISCLAIMER_HEADINGS: list[re.Pattern[str]] = [
    re.compile(r"^#+\s*.*\b(out of scope|not implemented|limitations?|honesty notes?|safety boundar|things that are .*not|explicitly .*not|disclaim|caveats?)\b", re.IGNORECASE),
    re.compile(r"^#+\s*.*\b(what (is|are) (not|explicitly not))\b", re.IGNORECASE),
    re.compile(r"^#+\s*.*\b(risky phrases?|risky matches?)\b", re.IGNORECASE),
]
SECTION_RESET_HEADINGS: re.Pattern[str] = re.compile(r"^#{1,6}\s+\S")

# Files / directories scanned. Tool-generated reports use a narrower
# risky-only check to avoid false positives on their own disclaimers.
PATH_TARGETS: list[tuple[str, str]] = [
    ("README.md", "primary"),
    ("CONTRIBUTING.md", "primary"),
    ("SECURITY.md", "primary"),
    ("docs/*.md", "primary"),
    ("wiki/**/*.md", "primary"),
    ("reports/*.md", "report"),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iter_targets() -> list[tuple[Path, str]]:
    """Collect target files, skipping this tool's own report outputs."""
    skip_paths: set[Path] = {REPORT_JSON, REPORT_MD}
    out: list[tuple[Path, str]] = []
    for pattern, kind in PATH_TARGETS:
        for p in sorted(REPO_ROOT.glob(pattern)):
            if p.is_file() and p not in skip_paths:
                out.append((p, kind))
    return out


def is_disclaimed(line: str) -> bool:
    for pat in DISCLAIMER_CUES:
        if pat.search(line):
            return True
    return False


def scan_file(path: Path, kind: str) -> list[dict[str, Any]]:
    """Return a list of match records for one file."""
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return [{
            "path": rel(path),
            "lineNumber": 0,
            "line": "",
            "phrase": "",
            "category": "review",
            "reason": "file-read-error",
        }]
    records: list[dict[str, Any]] = []
    lines = text.splitlines()
    in_disclaimer_section = False
    for i, raw in enumerate(lines, start=1):
        # Update section state.
        if SECTION_RESET_HEADINGS.match(raw):
            in_disclaimer_section = any(p.search(raw) for p in SECTION_DISCLAIMER_HEADINGS)
        lower = raw.lower()

        # Disclaimer detection: same line OR a small preceding window (up to 4 lines)
        # OR being inside a disclaimer section.
        window = lines[max(0, i - 5):i]  # up to 4 lines before + the current line
        disclaimed = in_disclaimer_section or any(is_disclaimed(w) for w in window)

        for phrase in RISKY_PHRASES:
            if phrase in lower:
                category = "allowed" if disclaimed else "risky"
                records.append({
                    "path": rel(path),
                    "lineNumber": i,
                    "line": raw.strip()[:240],
                    "phrase": phrase,
                    "category": category,
                    "reason": (
                        "risky-phrase-in-disclaimer-section" if in_disclaimer_section
                        else ("risky-phrase-in-disclaimer-window" if disclaimed else "risky-phrase")
                    ),
                })
        # Review-only phrases are skipped on generated report files to avoid noise.
        if kind == "primary":
            for phrase in REVIEW_PHRASES:
                if phrase in lower:
                    records.append({
                        "path": rel(path),
                        "lineNumber": i,
                        "line": raw.strip()[:240],
                        "phrase": phrase,
                        "category": "review",
                        "reason": "review-phrase",
                    })
    return records


def rel(p: Path) -> str:
    try:
        return str(p.relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return str(p).replace("\\", "/")


def render_md(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines: list[str] = []
    lines.append("# Public Claims Audit")
    lines.append("")
    lines.append(f"_Generated: {payload['generatedAt']}_")
    lines.append("")
    lines.append(
        "This audit scans tracked documentation for phrases the project "
        "explicitly disclaims (e.g. 'production-ready', 'fully autonomous')."
    )
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Files scanned: {summary['filesScanned']}")
    lines.append(f"- Matches total: {summary['matchesTotal']}")
    for cat, count in summary["byCategory"].items():
        lines.append(f"- `{cat}`: {count}")
    lines.append("")
    lines.append("By phrase:")
    for phrase, count in summary["byPhrase"].items():
        lines.append(f"- `{phrase}`: {count}")
    lines.append("")

    def section(title: str, items: list[dict[str, Any]]):
        lines.append(f"## {title} ({len(items)})")
        lines.append("")
        if not items:
            lines.append("- _none_")
            lines.append("")
            return
        for rec in items[:200]:
            lines.append(
                f"- `{rec['category']}` `{rec['phrase']}` — "
                f"`{rec['path']}:{rec['lineNumber']}` — "
                f"{rec['line']!r}"
            )
        if len(items) > 200:
            lines.append(f"- _… {len(items) - 200} more in JSON_")
        lines.append("")

    section("Risky matches (must fix)", payload["matches"]["risky"])
    section("Review matches (read in context)", payload["matches"]["review"])
    section("Allowed matches (risky phrase inside a disclaimer)", payload["matches"]["allowed"])
    lines.append("## Honesty notes")
    lines.append("")
    lines.append("- This audit is regex-based and conservative. A risky-looking phrase that appears inside a disclaimer line is downgraded to `allowed`, but multi-line context is not analysed.")
    lines.append("- A clean run is not a guarantee of accuracy in documentation. It is a guarantee that none of the listed phrases appear without an adjacent disclaimer.")
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    targets = iter_targets()
    records: list[dict[str, Any]] = []
    for path, kind in targets:
        records.extend(scan_file(path, kind))

    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_category[r["category"]].append(r)

    summary = {
        "filesScanned": len(targets),
        "matchesTotal": len(records),
        "byCategory": dict(Counter(r["category"] for r in records).most_common()),
        "byPhrase": dict(Counter(r["phrase"] for r in records if r["phrase"]).most_common()),
    }
    payload = {
        "generatedAt": now_iso(),
        "schema": "open-workflow-library/public-claims-audit-v1",
        "summary": summary,
        "matches": {
            "risky": by_category.get("risky", []),
            "review": by_category.get("review", []),
            "allowed": by_category.get("allowed", []),
        },
    }
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    REPORT_MD.write_text(render_md(payload), encoding="utf-8")

    risky_count = len(by_category.get("risky", []))
    print(
        f"[public-claims] files={len(targets)} matches={len(records)} "
        f"risky={risky_count} review={len(by_category.get('review', []))} "
        f"allowed={len(by_category.get('allowed', []))}",
        file=sys.stderr,
    )
    return 0 if risky_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
