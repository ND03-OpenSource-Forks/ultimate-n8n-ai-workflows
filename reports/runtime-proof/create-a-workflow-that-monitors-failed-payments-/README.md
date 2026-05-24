# Runtime Proof: `create-a-workflow-that-monitors-failed-payments-`

_Generated: 2026-05-24T00:48:36Z_

**Static validation only — not behaviourally executed.** The exported
workflow has *not* been imported into n8n, and no nodes have been run.
All URLs and credentials are placeholders.

## Prompt

> Create a workflow that monitors failed payments, updates a finance tracker, and notifies the customer success team.

## Inferred classification

- Category: `finance-admin`
- Trigger : `manual`
- Integrations: payments
- Action steps inferred: 1

Missing-assumption notes (raised by the prompt-to-IR MVP):
- Trigger defaulted to `manual`; clarify if scheduled or webhook is expected.

## Intermediate Representation

- IR file: `workflow.ir.json`
- IR steps: 2
- generationStatus: `planned`
- validationStatus: `needs-review`

## Exported n8n workflow

- File: `workflow.n8n.json`
- Nodes: 3
- Connections: 1
- `active`: False
- Generator: `open-workflow-library-prompt-to-n8n-mvp`

## Static validation summary

- Result: **PASS**
- Errors: 0
- Warnings: 0
- Review flags: 0

## What is proven by this file

- Prompt → IR → n8n workflow JSON produces a structurally valid n8n shape.
- The output passes the static n8n compatibility validator with no secrets and
  no real URLs.

## What is NOT proven

- That the workflow imports into n8n.
- That the workflow executes correctly.
- That the nodes have the right parameters for any real integration.
- That the prompt was interpreted with anything more than keyword rules.

