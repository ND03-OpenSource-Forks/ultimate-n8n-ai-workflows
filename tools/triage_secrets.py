#!/usr/bin/env python3
"""
triage_secrets.py
=================

Safety-first triage helper for the audit tool's secret findings.

Reads reports/workflow-audit.json and, for each finding, opens the source file
*locally* to classify the match -- but NEVER prints the matched value.
What it prints:

  - file path
  - category (same as audit)
  - match length
  - character-class fingerprint (e.g. 'lower+digit', 'mixed+special')
  - whether the value matches a known placeholder pattern
  - presence of nearby placeholder markers (INSERT, YOUR_, REPLACE, etc.)
  - heuristic verdict: PLACEHOLDER / NEEDS_REVIEW / LIKELY_REAL

It NEVER writes anything. It NEVER prints the matched value, the surrounding
raw workflow content, or any substring of the match.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Mirror of patterns used by audit_workflows.py
PATTERNS = {
    "openai-api-key":      re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    "anthropic-api-key":   re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b"),
    "github-token":        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "aws-access-key-id":   re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "google-api-key":      re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
    "slack-token":         re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"),
    "bearer-token":        re.compile(r"\bBearer\s+[A-Za-z0-9_\-\.=]{20,}\b"),
    "private-key-block":   re.compile(r"-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY-----"),
    "jwt-like":            re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
}

# Strings that, if the match equals one of these (case-insensitive), mean placeholder.
PLACEHOLDER_LITERALS = {
    "your_api_key", "your_token", "your-token", "your-api-key",
    "replace_me", "replaceme", "replace_with_your_value",
    "insert_your_key", "insert_your_token",
    "xxxxxxxx", "xxx", "placeholder",
    "your_webhook_url", "your_private_key",
    "yourbearertoken", "your_bearer_token",
}

# Nearby words (within +/- 80 chars) suggesting the value is illustrative, not real.
NEARBY_PLACEHOLDER_MARKERS = [
    "INSERT YOUR", "REPLACE WITH", "REPLACE_WITH", "YOUR_KEY", "YOUR_TOKEN",
    "YOUR API KEY", "YOUR_API_KEY", "PLACEHOLDER", "EXAMPLE_KEY", "EXAMPLE TOKEN",
    "<your", "<YOUR", "TODO:", "FIXME:", "DEMO_KEY", "DUMMY",
]


def charset_class(s: str) -> str:
    has_lower = bool(re.search(r"[a-z]", s))
    has_upper = bool(re.search(r"[A-Z]", s))
    has_digit = bool(re.search(r"\d", s))
    has_special = bool(re.search(r"[^A-Za-z0-9]", s))
    parts = []
    if has_lower: parts.append("lower")
    if has_upper: parts.append("upper")
    if has_digit: parts.append("digit")
    if has_special: parts.append("special")
    return "+".join(parts) if parts else "empty"


def looks_like_placeholder(value: str) -> bool:
    # Compare a normalised form of the value to known placeholder literals,
    # WITHOUT printing the value.
    norm = re.sub(r"[^A-Za-z0-9_]", "", value).lower()
    if norm in PLACEHOLDER_LITERALS:
        return True
    # Repeated character runs are typical of placeholders (xxxx, 00000, ...).
    if len(set(value.lower())) <= 3 and len(value) >= 6:
        return True
    return False


def nearby_markers(text: str, start: int, end: int) -> list[str]:
    window_lo = max(0, start - 80)
    window_hi = min(len(text), end + 80)
    window = text[window_lo:window_hi]
    hits = []
    for marker in NEARBY_PLACEHOLDER_MARKERS:
        if marker.lower() in window.lower():
            hits.append(marker)
    return hits


def verdict(category: str, match_value: str, markers: list[str]) -> str:
    if looks_like_placeholder(match_value):
        return "PLACEHOLDER"
    if markers:
        # Bearer tokens / private keys inside obvious template scaffolding.
        return "PLACEHOLDER" if category in ("private-key-block", "bearer-token") else "NEEDS_REVIEW"
    # High-confidence real-key shapes get LIKELY_REAL unless markers say otherwise.
    cs = charset_class(match_value)
    if "lower" in cs and "upper" in cs and "digit" in cs and len(match_value) >= 30:
        return "LIKELY_REAL"
    return "NEEDS_REVIEW"


def triage_file(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return [{"error": f"read failed: {exc}"}]

    results = []
    for category, pattern in PATTERNS.items():
        for m in pattern.finditer(text):
            value = m.group(0)
            markers = nearby_markers(text, m.start(), m.end())
            results.append({
                "category": category,
                "length": len(value),
                "charsetClass": charset_class(value),
                "isPlaceholderLiteral": looks_like_placeholder(value),
                "nearbyMarkers": markers,
                "verdict": verdict(category, value, markers),
            })
    return results


def main() -> int:
    audit_path = REPO_ROOT / "reports" / "workflow-audit.json"
    audit = json.load(audit_path.open("r", encoding="utf-8"))
    findings = audit.get("secretFindings", [])

    # Group findings by source path so we only open each file once.
    by_path: dict[str, list[dict]] = {}
    for f in findings:
        by_path.setdefault(f["sourcePath"], []).append(f)

    print(f"# Triage: {len(findings)} findings across {len(by_path)} files")
    print()
    counter = 0
    summary = {"PLACEHOLDER": 0, "NEEDS_REVIEW": 0, "LIKELY_REAL": 0}

    for src, items in sorted(by_path.items()):
        triaged = triage_file(REPO_ROOT / src)
        # The audit reported N findings for this file; the triage scan may
        # report M matches (same patterns). Align by category in order.
        # Iterate the *triaged* list since that's what we have safe metadata for.
        for t in triaged:
            counter += 1
            if "error" in t:
                print(f"#{counter} | {src} | ERROR: {t['error']}")
                continue
            v = t["verdict"]
            summary[v] = summary.get(v, 0) + 1
            print(
                f"#{counter} | {src}\n"
                f"    category    : {t['category']}\n"
                f"    length      : {t['length']}\n"
                f"    charsetClass: {t['charsetClass']}\n"
                f"    placeholderLiteral: {t['isPlaceholderLiteral']}\n"
                f"    nearbyMarkers     : {t['nearbyMarkers']}\n"
                f"    VERDICT     : {v}\n"
            )

    print("---")
    print(f"Summary: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
