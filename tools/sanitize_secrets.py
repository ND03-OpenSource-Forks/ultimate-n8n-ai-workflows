#!/usr/bin/env python3
"""
sanitize_secrets.py
===================

Replaces secret-like values inside workflow files with safe placeholders,
based on findings reported in `reports/workflow-audit.json`.

Safety guarantees
-----------------
- NEVER prints, writes, copies, or otherwise exposes the original value.
- NEVER prints surrounding raw workflow content.
- Validates JSON parses after every modification; rolls back the file if not.
- Operates on a fixed set of well-known patterns; does not invent placeholders.

What it does
------------
For each pattern category, replaces matches with category-specific placeholders:

  openai-api-key     -> YOUR_OPENAI_API_KEY
  anthropic-api-key  -> YOUR_ANTHROPIC_API_KEY
  github-token       -> YOUR_GITHUB_TOKEN
  aws-access-key-id  -> YOUR_AWS_ACCESS_KEY_ID
  google-api-key     -> YOUR_GOOGLE_API_KEY
  slack-token        -> YOUR_SLACK_TOKEN
  bearer-token       -> "Bearer YOUR_BEARER_TOKEN"  (preserves the "Bearer " prefix)
  jwt-like           -> YOUR_JWT_TOKEN
  private-key-block  -> body between BEGIN/END replaced with YOUR_PRIVATE_KEY,
                        ONLY if the body is base64-shaped (i.e. likely a real key);
                        template scaffolds with non-base64 bodies are left alone.

Usage
-----
    python tools/sanitize_secrets.py             # dry-run (default)
    python tools/sanitize_secrets.py --apply     # actually rewrite files
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Patterns and category-to-placeholder mapping
# ---------------------------------------------------------------------------

PATTERNS: list[tuple[str, re.Pattern[str], Callable[[re.Match[str]], str]]] = [
    (
        "openai-api-key",
        re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
        lambda m: "YOUR_OPENAI_API_KEY",
    ),
    (
        "anthropic-api-key",
        re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b"),
        lambda m: "YOUR_ANTHROPIC_API_KEY",
    ),
    (
        "github-token",
        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
        lambda m: "YOUR_GITHUB_TOKEN",
    ),
    (
        "aws-access-key-id",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        lambda m: "YOUR_AWS_ACCESS_KEY_ID",
    ),
    (
        "google-api-key",
        re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
        lambda m: "YOUR_GOOGLE_API_KEY",
    ),
    (
        "slack-token",
        re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"),
        lambda m: "YOUR_SLACK_TOKEN",
    ),
    (
        "bearer-token",
        re.compile(r"\b(Bearer\s+)[A-Za-z0-9_\-\.=]{20,}\b"),
        lambda m: f"{m.group(1)}YOUR_BEARER_TOKEN",
    ),
    (
        "jwt-like",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
        lambda m: "YOUR_JWT_TOKEN",
    ),
]

# Private key block is handled separately because the replacement targets the
# body between BEGIN and END, not the header itself.
PRIVATE_KEY_BEGIN = re.compile(
    r"-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY-----"
)
PRIVATE_KEY_PAIR = re.compile(
    r"(-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY-----)"
    r"(.*?)"
    r"(-----END\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY-----)",
    re.DOTALL,
)


def looks_like_real_private_key_body(body: str) -> bool:
    """A real PEM key body, after stripping whitespace and JSON-string artefacts,
    is base64 (A-Za-z0-9+/=) and at least ~100 characters long."""
    stripped = re.sub(r"[\s\"'`\\nrt]+", "", body)
    if len(stripped) < 100:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9+/=]+", stripped))


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def sanitize_text(text: str) -> tuple[str, dict[str, int]]:
    """Return (new_text, per-category replacement counts). NEVER returns the values."""
    counts: dict[str, int] = {}

    new_text = text
    for category, pattern, repl in PATTERNS:
        new_text, n = pattern.subn(repl, new_text)
        if n:
            counts[category] = counts.get(category, 0) + n

    # Private-key-block: only rewrite well-formed BEGIN..END pairs whose body
    # looks like a real key. Template scaffolds (e.g. body containing brackets
    # or "INSERT YOUR ...") are left alone.
    def _pk_sub(m: re.Match[str]) -> str:
        begin, body, end = m.group(1), m.group(2), m.group(3)
        if looks_like_real_private_key_body(body):
            # Preserve the literal "\n" sequence used by JSON-encoded private
            # keys -- many workflow files store them as one JSON string with
            # escaped newlines. Use the same separator the file already used.
            sep = "\\n" if "\\n" in body else "\n"
            return f"{begin}{sep}YOUR_PRIVATE_KEY{sep}{end}"
        return m.group(0)  # untouched

    new_text, _ = PRIVATE_KEY_PAIR.subn(_pk_sub, new_text)

    # Count private-key replacements separately by diffing for clarity.
    if new_text != text:
        pk_repls = len(re.findall(r"YOUR_PRIVATE_KEY", new_text)) - len(re.findall(r"YOUR_PRIVATE_KEY", text))
        if pk_repls > 0:
            counts["private-key-block"] = counts.get("private-key-block", 0) + pk_repls

    return new_text, counts


def sanitize_file(path: Path, apply: bool) -> dict[str, object]:
    record: dict[str, object] = {
        "path": str(path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "categoriesReplaced": {},
        "modified": False,
        "jsonValidBefore": None,
        "jsonValidAfter": None,
        "skippedReason": None,
    }
    try:
        original = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        record["skippedReason"] = f"read-failed: {exc.__class__.__name__}"
        return record

    # Confirm baseline parse
    try:
        json.loads(original)
        record["jsonValidBefore"] = True
    except json.JSONDecodeError:
        record["jsonValidBefore"] = False
        record["skippedReason"] = "baseline JSON parse failed; not touching"
        return record

    new_text, counts = sanitize_text(original)
    if not counts or new_text == original:
        record["skippedReason"] = "no matches"
        return record

    # Validate the sanitized result still parses.
    try:
        json.loads(new_text)
        record["jsonValidAfter"] = True
    except json.JSONDecodeError as exc:
        record["jsonValidAfter"] = False
        record["skippedReason"] = f"sanitization would invalidate JSON (line {exc.lineno})"
        # Do not mark categoriesReplaced because nothing was applied.
        return record

    record["categoriesReplaced"] = counts
    if apply:
        path.write_text(new_text, encoding="utf-8")
        record["modified"] = True
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="actually rewrite files (default: dry-run)")
    args = parser.parse_args()

    audit_path = REPO_ROOT / "reports" / "workflow-audit.json"
    if not audit_path.exists():
        print("[sanitize] reports/workflow-audit.json not found. Run audit first.", file=sys.stderr)
        return 1

    audit = json.load(audit_path.open("r", encoding="utf-8"))
    finding_paths = sorted({f["sourcePath"] for f in audit.get("secretFindings", [])})

    total_replacements: dict[str, int] = {}
    modified_files: list[dict[str, object]] = []
    skipped_files: list[dict[str, object]] = []

    for rel in finding_paths:
        p = REPO_ROOT / rel
        rec = sanitize_file(p, apply=args.apply)
        if rec["categoriesReplaced"]:
            modified_files.append(rec)
            for cat, n in rec["categoriesReplaced"].items():
                total_replacements[cat] = total_replacements.get(cat, 0) + n
        else:
            skipped_files.append(rec)

    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"[sanitize] mode={mode}")
    print(f"[sanitize] files considered : {len(finding_paths)}")
    print(f"[sanitize] files to change   : {len(modified_files)}")
    print(f"[sanitize] files skipped     : {len(skipped_files)}")
    print(f"[sanitize] replacements by category:")
    for cat, n in sorted(total_replacements.items()):
        print(f"    {cat}: {n}")
    if skipped_files:
        print(f"[sanitize] skipped (with reason):")
        for r in skipped_files:
            print(f"    {r['path']}: {r['skippedReason']}")

    # Persist a machine-readable record. Never includes raw values.
    out = {
        "mode": mode,
        "totalReplacements": total_replacements,
        "modifiedFiles": [
            {"path": r["path"], "categoriesReplaced": r["categoriesReplaced"]}
            for r in modified_files
        ],
        "skippedFiles": [
            {"path": r["path"], "skippedReason": r["skippedReason"]}
            for r in skipped_files
        ],
    }
    (REPO_ROOT / "reports" / "sanitize-run.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
