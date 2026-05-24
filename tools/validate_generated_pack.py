#!/usr/bin/env python3
"""
validate_generated_pack.py
==========================

Validate the Open Workflow Library Expansion Pack V0.

Checks:
  - every workflow folder has workflow.json, workflow.ir.json, README.md
  - workflow.json and workflow.ir.json parse as JSON
  - total workflow count >= 400
  - no duplicate IDs
  - no duplicate slugs
  - no secret-like patterns (api keys, JWTs, bearer tokens, private keys)
  - every workflow has at least 4 nodes (n8n) and at least 4 steps (IR)
  - every workflow has category metadata
  - generated catalog count matches generated folder count

Writes:
  - reports/expansion-pack-v0.json
  - reports/expansion-pack-v0.md

Exit code is 0 only if all required checks pass and the pack has >= 400 valid
workflows. Standard library only. Run from the repository root:

    python tools/validate_generated_pack.py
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
PACK_NAME = "open-workflow-library-v0"
PACK_DIR = REPO_ROOT / "workflows" / "generated" / PACK_NAME
CATALOG_PATH = REPO_ROOT / "catalog" / "generated-workflows.index.json"

REPORT_JSON = REPO_ROOT / "reports" / "expansion-pack-v0.json"
REPORT_MD = REPO_ROOT / "reports" / "expansion-pack-v0.md"

MIN_WORKFLOWS = 400
MIN_NODES = 4
MIN_STEPS = 4

# Secret-like patterns (same shape as audit_workflows.py).
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("openai-api-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("anthropic-api-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("aws-access-key-id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b")),
    ("bearer-token", re.compile(r"\bBearer\s+[A-Za-z0-9_\-\.=]{20,}\b")),
    (
        "private-key-block",
        re.compile(r"-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY-----"),
    ),
    (
        "jwt-like",
        re.compile(
            r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
        ),
    ),
]

ALLOWED_PLACEHOLDERS = {
    "YOUR_API_KEY",
    "YOUR_BEARER_TOKEN",
    "YOUR_WEBHOOK_URL",
    "YOUR_EMAIL",
    "YOUR_PHONE_NUMBER",
    "YOUR_CRM_ACCOUNT_ID",
    "YOUR_DATABASE_URL",
    "YOUR_SLACK_CHANNEL_ID",
    "REPLACE_WITH_YOUR_VALUE",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def detect_secrets(text: str) -> list[str]:
    findings: list[str] = []
    for category, pattern in SECRET_PATTERNS:
        for m in pattern.finditer(text):
            value = m.group(0)
            if value in ALLOWED_PLACEHOLDERS:
                continue
            findings.append(category)
    return findings


def iter_workflow_folders() -> list[Path]:
    out: list[Path] = []
    if not PACK_DIR.exists():
        return out
    for category_dir in sorted(PACK_DIR.iterdir()):
        if not category_dir.is_dir():
            continue
        for wf_dir in sorted(category_dir.iterdir()):
            if wf_dir.is_dir():
                out.append(wf_dir)
    return out


def validate() -> dict[str, Any]:
    folders = iter_workflow_folders()
    total = len(folders)

    missing_files: list[dict[str, Any]] = []
    invalid_json: list[dict[str, Any]] = []
    secret_findings: list[dict[str, Any]] = []
    structural_failures: list[dict[str, Any]] = []
    metadata_failures: list[dict[str, Any]] = []

    ids = Counter()
    slugs = Counter()
    category_counts: dict[str, int] = defaultdict(int)
    risk_counts: dict[str, int] = defaultdict(int)
    pattern_counts: dict[str, int] = defaultdict(int)
    has_readme = 0
    has_ir = 0
    valid_json_workflows = 0

    for folder in folders:
        category = folder.parent.name
        slug = folder.name
        slugs[slug] += 1
        category_counts[category] += 1

        wf_path = folder / "workflow.json"
        ir_path = folder / "workflow.ir.json"
        readme_path = folder / "README.md"

        # File presence
        missing = []
        if not wf_path.exists():
            missing.append("workflow.json")
        if not ir_path.exists():
            missing.append("workflow.ir.json")
        if not readme_path.exists():
            missing.append("README.md")
        if missing:
            missing_files.append({"slug": slug, "category": category, "missing": missing})

        if readme_path.exists():
            has_readme += 1

        # Parse + check workflow.json
        wf_doc: dict[str, Any] | None = None
        if wf_path.exists():
            try:
                wf_text = wf_path.read_text(encoding="utf-8")
                wf_doc = json.loads(wf_text)
                valid_json_workflows += 1
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                invalid_json.append({"file": rel(wf_path), "error": str(e)[:200]})
                wf_text = ""
            # Secret scan on raw text
            for cat in detect_secrets(wf_text):
                secret_findings.append({"file": rel(wf_path), "category": cat})

        # Parse + check workflow.ir.json
        ir_doc: dict[str, Any] | None = None
        if ir_path.exists():
            try:
                ir_text = ir_path.read_text(encoding="utf-8")
                ir_doc = json.loads(ir_text)
                has_ir += 1
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                invalid_json.append({"file": rel(ir_path), "error": str(e)[:200]})
                ir_text = ""
            for cat in detect_secrets(ir_text):
                secret_findings.append({"file": rel(ir_path), "category": cat})

        # README secret scan
        if readme_path.exists():
            try:
                readme_text = readme_path.read_text(encoding="utf-8")
                for cat in detect_secrets(readme_text):
                    secret_findings.append({"file": rel(readme_path), "category": cat})
            except UnicodeDecodeError:
                pass

        # Structural checks
        if isinstance(wf_doc, dict):
            nodes = wf_doc.get("nodes")
            if not isinstance(nodes, list) or len(nodes) < MIN_NODES:
                structural_failures.append({
                    "slug": slug,
                    "issue": f"workflow.json has fewer than {MIN_NODES} nodes",
                })
            # Catalog metadata: category tag and pack tag
            tags = wf_doc.get("tags") or []
            tag_names = [t.get("name") if isinstance(t, dict) else None for t in tags]
            if not any(isinstance(t, str) and t.startswith("category:") for t in tag_names):
                metadata_failures.append({"slug": slug, "issue": "missing category tag"})

        if isinstance(ir_doc, dict):
            steps = ir_doc.get("steps")
            if not isinstance(steps, list) or len(steps) < MIN_STEPS:
                structural_failures.append({
                    "slug": slug,
                    "issue": f"workflow.ir.json has fewer than {MIN_STEPS} steps",
                })
            wid = ir_doc.get("id")
            if isinstance(wid, str):
                ids[wid] += 1
            # IR-level metadata checks
            if ir_doc.get("frameworkSource") != "generated":
                metadata_failures.append({"slug": slug, "issue": "IR frameworkSource not 'generated'"})
            if not isinstance(ir_doc.get("integrations"), list):
                metadata_failures.append({"slug": slug, "issue": "IR missing integrations"})
            for r in ir_doc.get("risks") or []:
                if isinstance(r, str) and r.startswith("risk-level:"):
                    risk_counts[r.split(":", 1)[1]] += 1
                    break
            for t in ir_doc.get("tags") or []:
                if isinstance(t, str) and t.startswith("pattern:"):
                    pattern_counts[t.split(":", 1)[1]] += 1
                    break

    duplicate_ids = [i for i, c in ids.items() if c > 1]
    duplicate_slugs = [s for s, c in slugs.items() if c > 1]

    # Catalog cross-check
    catalog_count = None
    catalog_mismatch = None
    if CATALOG_PATH.exists():
        try:
            catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
            catalog_count = catalog.get("count")
            entries = catalog.get("entries") or []
            if not isinstance(catalog_count, int) or catalog_count != len(entries):
                catalog_mismatch = "catalog count does not match catalog entries length"
            elif catalog_count != total:
                catalog_mismatch = (
                    f"catalog count ({catalog_count}) does not match folder count ({total})"
                )
        except (UnicodeDecodeError, json.JSONDecodeError, OSError) as e:
            catalog_mismatch = f"catalog could not be read: {e}"
    else:
        catalog_mismatch = "catalog file does not exist"

    pass_checks = {
        "minWorkflowsMet": total >= MIN_WORKFLOWS,
        "noMissingFiles": not missing_files,
        "noInvalidJson": not invalid_json,
        "noDuplicateIds": not duplicate_ids,
        "noDuplicateSlugs": not duplicate_slugs,
        "noSecretFindings": not secret_findings,
        "noStructuralFailures": not structural_failures,
        "noMetadataFailures": not metadata_failures,
        "catalogConsistent": catalog_mismatch is None,
    }

    return {
        "generatedAt": now_iso(),
        "pack": PACK_NAME,
        "packDir": rel(PACK_DIR),
        "summary": {
            "totalFolders": total,
            "validJsonWorkflows": valid_json_workflows,
            "withIr": has_ir,
            "withReadme": has_readme,
            "duplicateSlugCount": len(duplicate_slugs),
            "duplicateIdCount": len(duplicate_ids),
            "secretFindingCount": len(secret_findings),
            "structuralFailureCount": len(structural_failures),
            "metadataFailureCount": len(metadata_failures),
            "catalogCount": catalog_count,
            "catalogMismatch": catalog_mismatch,
        },
        "perCategory": dict(sorted(category_counts.items())),
        "riskDistribution": dict(sorted(risk_counts.items())),
        "patternDistribution": dict(sorted(pattern_counts.items())),
        "missingFiles": missing_files[:50],
        "invalidJson": invalid_json[:50],
        "secretFindings": secret_findings[:50],
        "duplicateIds": duplicate_ids[:50],
        "duplicateSlugs": duplicate_slugs[:50],
        "structuralFailures": structural_failures[:50],
        "metadataFailures": metadata_failures[:50],
        "passChecks": pass_checks,
        "allChecksPassed": all(pass_checks.values()),
    }


def render_markdown(result: dict[str, Any]) -> str:
    s = result["summary"]
    lines: list[str] = []
    lines.append("# Expansion Pack V0 — Validation Report")
    lines.append("")
    lines.append(f"_Generated: {result['generatedAt']}_  ")
    lines.append(f"_Pack: `{result['pack']}`_  ")
    lines.append(f"_Pack dir: `{result['packDir']}`_")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---:|")
    lines.append(f"| Total workflow folders | {s['totalFolders']} |")
    lines.append(f"| Valid workflow.json files | {s['validJsonWorkflows']} |")
    lines.append(f"| Workflows with IR file | {s['withIr']} |")
    lines.append(f"| Workflows with README | {s['withReadme']} |")
    lines.append(f"| Duplicate slugs | {s['duplicateSlugCount']} |")
    lines.append(f"| Duplicate IDs | {s['duplicateIdCount']} |")
    lines.append(f"| Secret-like findings | {s['secretFindingCount']} |")
    lines.append(f"| Structural failures | {s['structuralFailureCount']} |")
    lines.append(f"| Metadata failures | {s['metadataFailureCount']} |")
    lines.append(f"| Catalog count | {s['catalogCount']} |")
    if s["catalogMismatch"]:
        lines.append(f"| Catalog mismatch | {s['catalogMismatch']} |")
    lines.append("")
    lines.append("## Per-category counts")
    lines.append("")
    lines.append("| Category | Count |")
    lines.append("|---|---:|")
    for cat, count in result["perCategory"].items():
        lines.append(f"| `{cat}` | {count} |")
    lines.append("")
    lines.append("## Risk distribution")
    lines.append("")
    if result["riskDistribution"]:
        lines.append("| Risk | Count |")
        lines.append("|---|---:|")
        for r, c in result["riskDistribution"].items():
            lines.append(f"| `{r}` | {c} |")
    else:
        lines.append("_No risk data extracted._")
    lines.append("")
    lines.append("## Pattern distribution")
    lines.append("")
    if result["patternDistribution"]:
        lines.append("| Pattern | Count |")
        lines.append("|---|---:|")
        for p, c in result["patternDistribution"].items():
            lines.append(f"| `{p}` | {c} |")
    else:
        lines.append("_No pattern data extracted._")
    lines.append("")
    lines.append("## Validation gates")
    lines.append("")
    lines.append("| Check | Pass |")
    lines.append("|---|:--:|")
    for k, v in result["passChecks"].items():
        lines.append(f"| `{k}` | {'YES' if v else 'NO'} |")
    lines.append("")
    overall = "ALL CHECKS PASSED" if result["allChecksPassed"] else "ONE OR MORE CHECKS FAILED"
    lines.append(f"**Overall:** {overall}")
    lines.append("")
    lines.append("## Validation limitations")
    lines.append("")
    lines.append("- This validator checks structure, metadata, and secret patterns.")
    lines.append("- It does **not** import the workflows into n8n or execute them.")
    lines.append("- A passing report is not a guarantee that any workflow runs successfully.")
    lines.append("- Human review is still required before importing into a live n8n instance.")
    lines.append("")
    lines.append("## Recommended review process")
    lines.append("")
    lines.append("1. Skim the category-level READMEs.")
    lines.append("2. Pick a representative workflow per pattern; import into a sandbox n8n instance.")
    lines.append("3. Replace placeholder URLs and credentials with non-production credentials.")
    lines.append("4. Execute the workflow against a sandbox endpoint and capture observed behaviour.")
    lines.append("5. File issues for any workflow whose IR or n8n JSON does not run as documented.")
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    result = validate()

    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(
        json.dumps(result, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    REPORT_MD.write_text(render_markdown(result), encoding="utf-8")

    s = result["summary"]
    print(
        f"[validate] total={s['totalFolders']} valid_json={s['validJsonWorkflows']} "
        f"with_ir={s['withIr']} with_readme={s['withReadme']} "
        f"dup_slugs={s['duplicateSlugCount']} dup_ids={s['duplicateIdCount']} "
        f"secrets={s['secretFindingCount']} structural={s['structuralFailureCount']} "
        f"metadata={s['metadataFailureCount']}",
        file=sys.stderr,
    )
    if not result["allChecksPassed"]:
        print("[validate] FAILED one or more checks", file=sys.stderr)
        return 1
    print("[validate] ALL CHECKS PASSED", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
