#!/usr/bin/env python3
"""
prompt_to_ir.py
===============

Deterministic, keyword-rule **MVP** that turns a short prompt into a draft
Universal Workflow IR. This is intentionally simple: it does not call an LLM
and does not promise that the result will run. It exists to prove the
prompt -> IR -> review pipeline before the real generator is built.

Outputs:
  - reports/prompt-to-ir-samples/<slug>.workflow.ir.json
  - reports/prompt-to-ir-samples/<slug>.md

Example:
    python tools/prompt_to_ir.py "Create a workflow that receives website
        leads, scores them, saves them to CRM, and alerts Slack"

The output IR carries `frameworkSource: "generated"`,
`generationStatus: "planned"`, and `validationStatus: "needs-review"`. It is
explicitly a draft, not a runnable workflow.

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "reports" / "prompt-to-ir-samples"
NAMESPACE = uuid.UUID("9a5d23c4-2b8e-4f1a-9c0a-7d6e5f4b3a21")
TIMESTAMP = "2026-05-24T00:00:00Z"

# Keyword rules: each rule maps a token-set to an inference.
INTEGRATION_RULES: list[tuple[set[str], str]] = [
    ({"slack"}, "slack"),
    ({"email", "mail", "smtp", "gmail", "mailgun"}, "email"),
    ({"sms", "twilio", "messagebird"}, "sms"),
    ({"crm", "hubspot", "salesforce", "pipedrive"}, "crm"),
    ({"sheet", "sheets", "spreadsheet"}, "sheets"),
    ({"airtable"}, "airtable"),
    ({"notion"}, "notion"),
    ({"github"}, "github"),
    ({"gitlab"}, "gitlab"),
    ({"jira"}, "jira"),
    ({"trello"}, "trello"),
    ({"zendesk", "freshdesk", "intercom", "helpdesk"}, "helpdesk"),
    ({"shopify", "woocommerce", "store", "ecommerce"}, "store"),
    ({"stripe", "payments"}, "payments"),
    ({"postgres", "mysql", "database", "db"}, "database"),
    ({"warehouse", "bigquery", "snowflake"}, "warehouse"),
    ({"openai", "anthropic", "llm", "gpt", "claude"}, "llm-service"),
    ({"telegram"}, "telegram"),
    ({"discord"}, "discord"),
    ({"teams", "microsoft"}, "microsoft-teams"),
    ({"webhook"}, "webhook"),
    ({"http", "api", "rest"}, "http"),
]

CATEGORY_RULES: list[tuple[set[str], str]] = [
    ({"lead", "leads", "sales", "deal", "opportunity", "pipeline", "crm"}, "sales"),
    ({"campaign", "marketing", "newsletter", "subscriber", "audience"}, "marketing"),
    ({"ticket", "support", "csat", "helpdesk"}, "customer-support"),
    ({"order", "cart", "store", "ecommerce", "checkout", "refund"}, "ecommerce"),
    ({"patient", "intake", "appointment", "ehr"}, "healthcare-admin"),
    ({"caregiver", "homecare", "evv", "visit"}, "homecare-admin"),
    ({"candidate", "applicant", "ats", "recruit", "hire"}, "hr-recruiting"),
    ({"invoice", "vendor", "expense", "accounting", "finance"}, "finance-admin"),
    ({"matter", "legal", "contract", "filing"}, "legal-admin"),
    ({"student", "enrollment", "lms", "course"}, "education"),
    ({"listing", "mls", "showing"}, "real-estate"),
    ({"trial", "subscription", "saas", "workspace"}, "saas-ops"),
    ({"ci", "deploy", "release", "build", "pipeline"}, "devops"),
    ({"warehouse", "dataset", "pipeline", "etl", "schema"}, "data-engineering"),
    ({"post", "content", "social", "publish"}, "content-social"),
    ({"siem", "incident", "vuln", "phishing", "iam", "access"}, "it-ops-security"),
    ({"project", "task", "milestone"}, "project-management"),
    ({"renewal", "churn", "csm", "health-score"}, "customer-success"),
    ({"shipment", "carrier", "wms", "fulfillment"}, "logistics-operations"),
    ({"intranet", "policy", "supply"}, "internal-tools"),
    ({"agent", "llm", "answer", "guardrail"}, "ai-agents"),
]

TRIGGER_RULES: list[tuple[set[str], str]] = [
    ({"receive", "receives", "webhook", "incoming", "submission", "form"}, "webhook"),
    ({"schedule", "daily", "hourly", "weekly", "every", "cron", "interval"}, "cron"),
    ({"manual", "on demand", "ad-hoc"}, "manual"),
    ({"email", "inbox"}, "email"),
]

ACTION_RULES: list[tuple[set[str], tuple[str, str]]] = [
    # token-set -> (step-kind, step-name)
    ({"score", "scoring", "rank", "ranks"}, ("code", "Score Record")),
    ({"transform", "format", "normalize", "normalise"}, ("transform", "Normalize Payload")),
    ({"save", "store", "persist", "save them", "saves"}, ("http", "Store Record")),
    ({"alert", "notify", "alerts", "ping"}, ("http", "Send Notification")),
    ({"create", "upsert", "insert"}, ("http", "Create Record")),
    ({"enrich", "enrichment", "lookup"}, ("http", "Enrich Record")),
    ({"validate", "check", "verify"}, ("branch", "Validate Input")),
    ({"summarize", "summarise", "digest"}, ("code", "Summarize Items")),
    ({"respond", "reply"}, ("respond", "Respond")),
]


def tokenize(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if t}


def infer_category(tokens: set[str]) -> str:
    for required, cat in CATEGORY_RULES:
        if required & tokens:
            return cat
    return "internal-tools"


def infer_integrations(tokens: set[str]) -> list[str]:
    out: list[str] = []
    for required, integ in INTEGRATION_RULES:
        if required & tokens and integ not in out:
            out.append(integ)
    return out


def infer_trigger(tokens: set[str]) -> str:
    for required, kind in TRIGGER_RULES:
        if required & tokens:
            return kind
    return "manual"


def infer_actions(tokens: set[str]) -> list[tuple[str, str]]:
    matched: list[tuple[str, str]] = []
    seen_names: set[str] = set()
    for required, (kind, name) in ACTION_RULES:
        if required & tokens and name not in seen_names:
            matched.append((kind, name))
            seen_names.add(name)
    return matched


def slugify(text: str) -> str:
    t = text.lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:64] or "untitled"


def build_ir(prompt: str) -> tuple[dict[str, Any], dict[str, Any]]:
    tokens = tokenize(prompt)
    category = infer_category(tokens)
    integrations = infer_integrations(tokens)
    trigger = infer_trigger(tokens)
    actions = infer_actions(tokens)

    # Build IR steps deterministically.
    steps: list[dict[str, Any]] = []
    steps.append({
        "id": "trigger",
        "kind": "source",
        "name": {"webhook": "Webhook Trigger", "cron": "Schedule Trigger",
                 "manual": "Manual Trigger", "email": "Email Trigger"}.get(trigger, "Trigger"),
        "frameworkNodeType": f"draft-trigger-{trigger}",
        "params": {},
        "next": ["step-1"] if actions else [],
    })
    for i, (kind, name) in enumerate(actions, start=1):
        next_ids = [f"step-{i + 1}"] if i < len(actions) else []
        steps.append({
            "id": f"step-{i}",
            "kind": kind,
            "name": name,
            "frameworkNodeType": f"draft-{kind}",
            "params": {},
            "next": next_ids,
        })

    # If the model inferred no actions, add a placeholder transform so the IR
    # still satisfies the "at least one transformation/branch" guidance.
    if not actions:
        steps.append({
            "id": "step-1",
            "kind": "transform",
            "name": "Transform Payload (placeholder)",
            "frameworkNodeType": "draft-transform",
            "params": {},
            "next": [],
        })
        steps[0]["next"] = ["step-1"]

    slug = slugify(prompt)[:48] or "prompt-draft"
    workflow_id = str(uuid.uuid5(NAMESPACE, slug + "|" + prompt[:200]))

    missing_assumptions: list[str] = []
    if not integrations:
        missing_assumptions.append("No integrations could be inferred from the prompt.")
    if trigger == "manual" and "receive" not in tokens and "trigger" not in tokens:
        missing_assumptions.append("Trigger defaulted to `manual`; clarify if scheduled or webhook is expected.")
    if not actions:
        missing_assumptions.append("No concrete action verbs were detected; the steps list is a placeholder.")
    if category == "internal-tools":
        missing_assumptions.append("Category defaulted to `internal-tools`; specify a domain to refine.")

    ir = {
        "id": workflow_id,
        "name": f"Draft from prompt: {prompt[:60]}",
        "description": prompt,
        "frameworkSource": "generated",
        "goal": prompt[:200],
        "trigger": {"kind": trigger, "config": {}},
        "steps": steps,
        "integrations": integrations,
        "credentialsRequired": [
            {"name": f"{i}_credentials", "kind": "apiKey", "service": i}
            for i in integrations
        ],
        "inputs": [
            {"name": "payload", "type": "object", "required": True,
             "description": "Draft input payload. Shape not validated."}
        ],
        "outputs": [
            {"name": "result", "type": "object",
             "description": "Draft output object. Not validated."}
        ],
        "risks": [
            "draft-only",
            "not-validated",
            "rule-based-inference",
        ],
        "tags": [
            f"category:{category}",
            "prompt-to-ir-mvp",
            "draft",
        ],
        "sourceWorkflowPath": "",
        "generationStatus": "planned",
        "validationStatus": "needs-review",
        "createdAt": TIMESTAMP,
        "updatedAt": TIMESTAMP,
    }
    meta = {
        "prompt": prompt,
        "slug": slug,
        "category": category,
        "trigger": trigger,
        "integrations": integrations,
        "actions": [{"kind": k, "name": n} for k, n in actions],
        "missingAssumptions": missing_assumptions,
        "tokensConsidered": sorted(tokens),
    }
    return ir, meta


def render_md(ir: dict[str, Any], meta: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# Prompt-to-IR Draft: `{meta['slug']}`")
    lines.append("")
    lines.append(f"_Generated: {ir['createdAt']}_")
    lines.append("")
    lines.append("**Validation status: draft only.** This file is the deterministic-MVP")
    lines.append("output of a keyword-rule classifier. It is not validated, not imported,")
    lines.append("and not runnable. Use it as a starting point for human review.")
    lines.append("")
    lines.append("## Prompt")
    lines.append("")
    lines.append(f"> {meta['prompt']}")
    lines.append("")
    lines.append("## Detected goal")
    lines.append("")
    lines.append(ir["goal"])
    lines.append("")
    lines.append("## Inferences")
    lines.append("")
    lines.append(f"- Category: `{meta['category']}`")
    lines.append(f"- Trigger : `{meta['trigger']}`")
    lines.append(f"- Integrations: {', '.join(meta['integrations']) or '(none)'}")
    lines.append(f"- Action steps inferred: {len(meta['actions'])}")
    lines.append("")
    if meta["actions"]:
        lines.append("| # | Kind | Name |")
        lines.append("|---:|---|---|")
        for i, a in enumerate(meta["actions"], start=1):
            lines.append(f"| {i} | `{a['kind']}` | {a['name']} |")
        lines.append("")
    lines.append("## Missing assumptions")
    lines.append("")
    if meta["missingAssumptions"]:
        for m in meta["missingAssumptions"]:
            lines.append(f"- {m}")
    else:
        lines.append("- _None detected by the rule set._")
    lines.append("")
    lines.append("## Honesty notes")
    lines.append("")
    lines.append("- This MVP uses a static keyword rule set. It will miss synonyms and context.")
    lines.append("- No n8n workflow JSON is emitted. The IR is a *draft*, not a buildable workflow.")
    lines.append("- The repair-engine, validator, and search CLI all treat draft IRs as `needs-review`.")
    lines.append("- Once the LLM-backed generator lands, this tool will be reused as a deterministic")
    lines.append("  fallback and as a unit-test baseline for the LLM output.")
    lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Prompt-to-IR MVP (deterministic, rule-based).")
    p.add_argument("prompt", nargs="+", help="The natural-language prompt to draft from.")
    p.add_argument("--slug", help="Override the output slug.")
    args = p.parse_args(argv)

    prompt = " ".join(args.prompt).strip()
    if not prompt:
        print("[prompt2ir] empty prompt", file=sys.stderr)
        return 2

    ir, meta = build_ir(prompt)
    slug = args.slug or meta["slug"]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ir_path = OUT_DIR / f"{slug}.workflow.ir.json"
    md_path = OUT_DIR / f"{slug}.md"
    ir_path.write_text(json.dumps(ir, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    md_path.write_text(render_md(ir, meta), encoding="utf-8")

    print(
        f"[prompt2ir] wrote {ir_path.relative_to(REPO_ROOT)} "
        f"category={meta['category']} trigger={meta['trigger']} "
        f"integrations={meta['integrations']} steps={len(ir['steps'])}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
