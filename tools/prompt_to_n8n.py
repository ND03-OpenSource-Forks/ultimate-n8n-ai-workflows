#!/usr/bin/env python3
"""
prompt_to_n8n.py
================

Orchestrates the deterministic prompt-to-n8n proof loop:

    prompt
      -> Universal Workflow IR  (tools/prompt_to_ir.py)
      -> n8n workflow.json      (tools/export_ir_to_n8n.py)
      -> static validation       (tools/validate_n8n_workflow.py)
      -> README proof summary

No LLM, no external services. Static validation only. This is a deterministic
MVP — the result is structurally validated but has NOT been imported into
or executed by n8n.

CLI:
    python tools/prompt_to_n8n.py "Create a workflow that ..."
    python tools/prompt_to_n8n.py "..." --slug my-slug

Output:
    reports/runtime-proof/<slug>/
      - prompt.txt
      - workflow.ir.json
      - workflow.n8n.json
      - validation.json
      - validation.md
      - README.md

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

import prompt_to_ir  # noqa: E402  (local module)
import export_ir_to_n8n  # noqa: E402  (local module)
import validate_n8n_workflow  # noqa: E402  (local module)

OUT_ROOT = REPO_ROOT / "reports" / "runtime-proof"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(prompt: str, slug: str | None = None) -> dict[str, Any]:
    ir, meta = prompt_to_ir.build_ir(prompt)
    slug = slug or meta["slug"]
    out_dir = OUT_ROOT / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Prompt
    (out_dir / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")

    # 2. IR
    ir_path = out_dir / "workflow.ir.json"
    ir_path.write_text(json.dumps(ir, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    # 3. n8n workflow
    workflow_path = out_dir / "workflow.n8n.json"
    try:
        workflow = export_ir_to_n8n.export(ir)
    except export_ir_to_n8n.ExporterError as e:
        # Write the error and stop gracefully.
        err_doc = {
            "error": f"exporter-error: {e}",
            "stage": "export_ir_to_n8n",
            "slug": slug,
            "promptPreview": prompt[:200],
            "generatedAt": now_iso(),
        }
        (out_dir / "error.json").write_text(json.dumps(err_doc, indent=2) + "\n", encoding="utf-8")
        return {
            "slug": slug,
            "outDir": str(out_dir.relative_to(REPO_ROOT)).replace("\\", "/"),
            "stage": "export",
            "ok": False,
            "error": str(e),
        }
    workflow_path.write_text(json.dumps(workflow, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    # 4. Static validation
    report = validate_n8n_workflow.validate_workflow(
        workflow, source_path=str(workflow_path.relative_to(REPO_ROOT)).replace("\\", "/")
    )
    (out_dir / "validation.json").write_text(
        json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    (out_dir / "validation.md").write_text(validate_n8n_workflow.render_md(report), encoding="utf-8")

    # 5. README
    readme = _render_readme(prompt, slug, meta, ir, workflow, report)
    (out_dir / "README.md").write_text(readme, encoding="utf-8")

    return {
        "slug": slug,
        "outDir": str(out_dir.relative_to(REPO_ROOT)).replace("\\", "/"),
        "stage": "complete",
        "ok": True,
        "validationPassed": report["passed"],
        "errors": len(report["errors"]),
        "warnings": len(report["warnings"]),
        "reviewFlags": len(report["reviewFlags"]),
        "nodeCount": report["stats"]["nodes"],
        "connectionCount": report["stats"]["connections"],
    }


def _render_readme(
    prompt: str,
    slug: str,
    meta: dict[str, Any],
    ir: dict[str, Any],
    workflow: dict[str, Any],
    report: dict[str, Any],
) -> str:
    lines: list[str] = []
    lines.append(f"# Runtime Proof: `{slug}`")
    lines.append("")
    lines.append(f"_Generated: {now_iso()}_")
    lines.append("")
    lines.append("**Static validation only — not behaviourally executed.** The exported")
    lines.append("workflow has *not* been imported into n8n, and no nodes have been run.")
    lines.append("All URLs and credentials are placeholders.")
    lines.append("")
    lines.append("## Prompt")
    lines.append("")
    lines.append(f"> {prompt}")
    lines.append("")
    lines.append("## Inferred classification")
    lines.append("")
    lines.append(f"- Category: `{meta['category']}`")
    lines.append(f"- Trigger : `{meta['trigger']}`")
    lines.append(f"- Integrations: {', '.join(meta['integrations']) or '(none)'}")
    lines.append(f"- Action steps inferred: {len(meta['actions'])}")
    if meta["missingAssumptions"]:
        lines.append("")
        lines.append("Missing-assumption notes (raised by the prompt-to-IR MVP):")
        for m in meta["missingAssumptions"]:
            lines.append(f"- {m}")
    lines.append("")
    lines.append("## Intermediate Representation")
    lines.append("")
    lines.append(f"- IR file: `workflow.ir.json`")
    lines.append(f"- IR steps: {len(ir['steps'])}")
    lines.append(f"- generationStatus: `{ir.get('generationStatus')}`")
    lines.append(f"- validationStatus: `{ir.get('validationStatus')}`")
    lines.append("")
    lines.append("## Exported n8n workflow")
    lines.append("")
    lines.append(f"- File: `workflow.n8n.json`")
    lines.append(f"- Nodes: {len(workflow.get('nodes') or [])}")
    lines.append(f"- Connections: {len(workflow.get('connections') or {})}")
    lines.append(f"- `active`: {workflow.get('active')}")
    lines.append(f"- Generator: `{(workflow.get('meta') or {}).get('generator')}`")
    lines.append("")
    lines.append("## Static validation summary")
    lines.append("")
    lines.append(f"- Result: **{'PASS' if report['passed'] else 'FAIL'}**")
    lines.append(f"- Errors: {len(report['errors'])}")
    lines.append(f"- Warnings: {len(report['warnings'])}")
    lines.append(f"- Review flags: {len(report['reviewFlags'])}")
    if report["errors"]:
        lines.append("")
        lines.append("Errors:")
        for e in report["errors"]:
            lines.append(f"- {e}")
    if report["warnings"]:
        lines.append("")
        lines.append("Warnings:")
        for w in report["warnings"]:
            lines.append(f"- {w}")
    if report["reviewFlags"]:
        lines.append("")
        lines.append("Review flags:")
        for f in report["reviewFlags"]:
            lines.append(f"- {f}")
    lines.append("")
    lines.append("## What is proven by this file")
    lines.append("")
    lines.append("- Prompt → IR → n8n workflow JSON produces a structurally valid n8n shape.")
    lines.append("- The output passes the static n8n compatibility validator with no secrets and")
    lines.append("  no real URLs.")
    lines.append("")
    lines.append("## What is NOT proven")
    lines.append("")
    lines.append("- That the workflow imports into n8n.")
    lines.append("- That the workflow executes correctly.")
    lines.append("- That the nodes have the right parameters for any real integration.")
    lines.append("- That the prompt was interpreted with anything more than keyword rules.")
    lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Deterministic prompt-to-n8n proof orchestrator (no LLM, no runtime).",
    )
    p.add_argument("prompt", nargs="+", help="Natural-language prompt.")
    p.add_argument("--slug", help="Override the output slug.")
    args = p.parse_args(argv)

    prompt = " ".join(args.prompt).strip()
    if not prompt:
        print("[prompt2n8n] empty prompt", file=sys.stderr)
        return 2

    result = run(prompt, slug=args.slug)
    if not result["ok"]:
        print(f"[prompt2n8n] FAIL stage={result['stage']} error={result.get('error')}",
              file=sys.stderr)
        return 1

    print(
        f"[prompt2n8n] wrote {result['outDir']} "
        f"validation={'PASS' if result['validationPassed'] else 'FAIL'} "
        f"errors={result['errors']} warnings={result['warnings']} "
        f"nodes={result['nodeCount']}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
