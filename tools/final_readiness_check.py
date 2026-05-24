#!/usr/bin/env python3
"""
final_readiness_check.py
========================

Single-command orchestrator for the maintainer release checklist's hard
gates. Runs:

  - tools/audit_workflows.py
  - tools/validate_generated_pack.py
  - tools/build_unified_catalog.py
  - tools/validate_schemas.py
  - tools/analyze_duplicates.py
  - tools/build_review_queue.py
  - tools/audit_public_claims.py
  - tools/prompt_to_n8n.py     (smoke test)

Exit code:
  0 — every hard gate passed.
  1 — at least one hard gate failed (review queue pending items and
       duplicates are warnings, not failures).

Hard gates:
  - audit.summary.possibleSecretFindings == 0
  - audit.summary.invalidJsonFiles == 0
  - validate_generated_pack.py exited 0
  - validate_schemas.py exited 0
  - prompt_to_n8n.py smoke exited 0 AND its validation.passed is true
  - audit_public_claims.py reported 0 risky matches

Outputs:
  reports/final-readiness-check.json
  reports/final-readiness-check.md

Standard library only.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable or "python"
SMOKE_PROMPT = (
    "Create a workflow that receives website leads, scores them, "
    "saves them to CRM, and alerts Slack."
)
SMOKE_SLUG = "final-readiness-smoke"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_step(name: str, argv: list[str]) -> dict[str, Any]:
    started = now_iso()
    proc = subprocess.run(argv, cwd=str(REPO_ROOT), check=False,
                          capture_output=True, text=True)
    return {
        "name": name,
        "argv": argv,
        "startedAt": started,
        "endedAt": now_iso(),
        "exitCode": proc.returncode,
        "stdoutTail": (proc.stdout or "").splitlines()[-5:],
        "stderrTail": (proc.stderr or "").splitlines()[-5:],
    }


def safe_load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def main() -> int:
    steps: list[dict[str, Any]] = []
    steps.append(run_step("audit", [PY, "tools/audit_workflows.py"]))
    steps.append(run_step("validate_generated_pack",
                          [PY, "tools/validate_generated_pack.py"]))
    steps.append(run_step("build_unified_catalog",
                          [PY, "tools/build_unified_catalog.py"]))
    steps.append(run_step("validate_schemas", [PY, "tools/validate_schemas.py"]))
    steps.append(run_step("analyze_duplicates", [PY, "tools/analyze_duplicates.py"]))
    steps.append(run_step("prompt_to_n8n_smoke",
                          [PY, "tools/prompt_to_n8n.py", "--slug", SMOKE_SLUG,
                           SMOKE_PROMPT]))
    steps.append(run_step("build_review_queue",
                          [PY, "tools/build_review_queue.py"]))
    steps.append(run_step("audit_public_claims",
                          [PY, "tools/audit_public_claims.py"]))

    # Resolve hard-gate state from reports.
    audit_doc = safe_load(REPO_ROOT / "reports" / "workflow-audit.json")
    findings = (audit_doc or {}).get("summary", {}).get("possibleSecretFindings", -1)
    invalid_json = (audit_doc or {}).get("summary", {}).get("invalidJsonFiles", -1)

    smoke_validation_path = (REPO_ROOT / "reports" / "runtime-proof" /
                             SMOKE_SLUG / "validation.json")
    smoke_validation = safe_load(smoke_validation_path)
    smoke_passed = bool(smoke_validation and smoke_validation.get("passed"))

    public_claims = safe_load(REPO_ROOT / "reports" / "public-claims-audit.json")
    risky_count = len((public_claims or {}).get("matches", {}).get("risky", []) or [])

    review_queue = safe_load(REPO_ROOT / "reports" / "review-queue.json")
    review_total = (review_queue or {}).get("summary", {}).get("total", 0)

    by_step = {s["name"]: s for s in steps}

    hard_gates = {
        "audit_exit_zero": by_step["audit"]["exitCode"] == 0,
        "audit_no_secret_findings": findings == 0,
        "audit_no_invalid_json": invalid_json == 0,
        "validate_generated_pack_exit_zero": by_step["validate_generated_pack"]["exitCode"] == 0,
        "validate_schemas_exit_zero": by_step["validate_schemas"]["exitCode"] == 0,
        "prompt_to_n8n_smoke_exit_zero": by_step["prompt_to_n8n_smoke"]["exitCode"] == 0,
        "prompt_to_n8n_smoke_validation_passed": smoke_passed,
        "public_claims_no_risky": risky_count == 0,
    }
    soft_warnings: list[str] = []
    if by_step["build_unified_catalog"]["exitCode"] != 0:
        soft_warnings.append("build_unified_catalog exited non-zero")
    if by_step["build_review_queue"]["exitCode"] != 0:
        soft_warnings.append("build_review_queue exited non-zero")
    if by_step["analyze_duplicates"]["exitCode"] != 0:
        soft_warnings.append("analyze_duplicates exited non-zero")
    if review_total > 0:
        soft_warnings.append(f"review queue has {review_total} pending items (informational only)")

    all_hard_passed = all(hard_gates.values())
    payload = {
        "generatedAt": now_iso(),
        "schema": "open-workflow-library/final-readiness-v1",
        "steps": steps,
        "hardGates": hard_gates,
        "hardGatesAllPassed": all_hard_passed,
        "softWarnings": soft_warnings,
        "metrics": {
            "audit": {"possibleSecretFindings": findings, "invalidJsonFiles": invalid_json},
            "promptToN8nSmoke": {
                "slug": SMOKE_SLUG,
                "validationPassed": smoke_passed,
                "errors": len((smoke_validation or {}).get("errors", []) or []),
                "warnings": len((smoke_validation or {}).get("warnings", []) or []),
            },
            "publicClaims": {"riskyCount": risky_count},
            "reviewQueue": {"total": review_total},
        },
    }

    out_json = REPO_ROOT / "reports" / "final-readiness-check.json"
    out_md = REPO_ROOT / "reports" / "final-readiness-check.md"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n",
                        encoding="utf-8")
    out_md.write_text(render_md(payload), encoding="utf-8")

    print(
        f"[final-readiness] hard_gates_all_passed={all_hard_passed} "
        f"secrets={findings} invalid_json={invalid_json} "
        f"smoke_passed={smoke_passed} risky_claims={risky_count} "
        f"review_queue={review_total}",
        file=sys.stderr,
    )
    return 0 if all_hard_passed else 1


def render_md(payload: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# Final Readiness Check")
    lines.append("")
    lines.append(f"_Generated: {payload['generatedAt']}_")
    lines.append("")
    lines.append("## Hard gates")
    lines.append("")
    lines.append("| Gate | Result |")
    lines.append("|---|:--:|")
    for k, v in payload["hardGates"].items():
        lines.append(f"| `{k}` | {'PASS' if v else 'FAIL'} |")
    lines.append("")
    lines.append(f"**Overall:** {'ALL PASSED' if payload['hardGatesAllPassed'] else 'ONE OR MORE FAILED'}")
    lines.append("")
    lines.append("## Soft warnings (informational)")
    lines.append("")
    if payload["softWarnings"]:
        for w in payload["softWarnings"]:
            lines.append(f"- {w}")
    else:
        lines.append("- _none_")
    lines.append("")
    lines.append("## Metrics")
    lines.append("")
    m = payload["metrics"]
    lines.append(f"- audit: secrets={m['audit']['possibleSecretFindings']}, invalid_json={m['audit']['invalidJsonFiles']}")
    lines.append(
        f"- prompt-to-n8n smoke (`{m['promptToN8nSmoke']['slug']}`): "
        f"validationPassed={m['promptToN8nSmoke']['validationPassed']}, "
        f"errors={m['promptToN8nSmoke']['errors']}, "
        f"warnings={m['promptToN8nSmoke']['warnings']}"
    )
    lines.append(f"- public claims: risky={m['publicClaims']['riskyCount']}")
    lines.append(f"- review queue: total={m['reviewQueue']['total']} (informational)")
    lines.append("")
    lines.append("## Steps run")
    lines.append("")
    for s in payload["steps"]:
        lines.append(f"- `{s['name']}` exit={s['exitCode']}")
    lines.append("")
    lines.append("## Honesty notes")
    lines.append("")
    lines.append("- This check runs static validators only. It does not import any workflow into n8n and does not execute any node.")
    lines.append("- A clean run means the hard gates passed for this commit; it is not a behavioural-validation claim.")
    lines.append("")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
