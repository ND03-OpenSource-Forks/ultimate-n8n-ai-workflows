# Runtime Proof: `create-a-workflow-that-checks-support-tickets-ev`

_Generated: 2026-05-24T00:48:34Z_

**Static validation only — not behaviourally executed.** The exported
workflow has *not* been imported into n8n, and no nodes have been run.
All URLs and credentials are placeholders.

## Prompt

> Create a workflow that checks support tickets every morning, summarizes urgent tickets, and sends a manager digest.

## Inferred classification

- Category: `customer-support`
- Trigger : `cron`
- Integrations: (none)
- Action steps inferred: 2

Missing-assumption notes (raised by the prompt-to-IR MVP):
- No integrations could be inferred from the prompt.

## Intermediate Representation

- IR file: `workflow.ir.json`
- IR steps: 3
- generationStatus: `planned`
- validationStatus: `needs-review`

## Exported n8n workflow

- File: `workflow.n8n.json`
- Nodes: 4
- Connections: 2
- `active`: False
- Generator: `open-workflow-library-prompt-to-n8n-mvp`

## Static validation summary

- Result: **PASS**
- Errors: 0
- Warnings: 1
- Review flags: 1

Warnings:
- workflow contains 1 code node(s); flagged for review

Review flags:
- code-node-needs-review:Summarize Items

## What is proven by this file

- Prompt → IR → n8n workflow JSON produces a structurally valid n8n shape.
- The output passes the static n8n compatibility validator with no secrets and
  no real URLs.

## What is NOT proven

- That the workflow imports into n8n.
- That the workflow executes correctly.
- That the nodes have the right parameters for any real integration.
- That the prompt was interpreted with anything more than keyword rules.

