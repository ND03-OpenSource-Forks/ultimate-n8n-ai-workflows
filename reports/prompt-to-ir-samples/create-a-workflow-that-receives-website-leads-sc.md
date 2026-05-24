# Prompt-to-IR Draft: `create-a-workflow-that-receives-website-leads-sc`

_Generated: 2026-05-24T00:00:00Z_

**Validation status: draft only.** This file is the deterministic-MVP
output of a keyword-rule classifier. It is not validated, not imported,
and not runnable. Use it as a starting point for human review.

## Prompt

> Create a workflow that receives website leads, scores them, saves them to CRM, and alerts Slack

## Detected goal

Create a workflow that receives website leads, scores them, saves them to CRM, and alerts Slack

## Inferences

- Category: `sales`
- Trigger : `webhook`
- Integrations: slack, crm
- Action steps inferred: 3

| # | Kind | Name |
|---:|---|---|
| 1 | `http` | Store Record |
| 2 | `http` | Send Notification |
| 3 | `http` | Create Record |

## Missing assumptions

- _None detected by the rule set._

## Honesty notes

- This MVP uses a static keyword rule set. It will miss synonyms and context.
- No n8n workflow JSON is emitted. The IR is a *draft*, not a buildable workflow.
- The repair-engine, validator, and search CLI all treat draft IRs as `needs-review`.
- Once the LLM-backed generator lands, this tool will be reused as a deterministic
  fallback and as a unit-test baseline for the LLM output.

