# Runtime Proof: `create-a-workflow-for-homecare-admin-intake-that`

_Generated: 2026-05-24T00:48:35Z_

**Static validation only — not behaviourally executed.** The exported
workflow has *not* been imported into n8n, and no nodes have been run.
All URLs and credentials are placeholders.

## Prompt

> Create a workflow for homecare admin intake that receives a referral, checks required documents, sends an internal task, and escalates missing information to a human.

## Inferred classification

- Category: `healthcare-admin`
- Trigger : `webhook`
- Integrations: (none)
- Action steps inferred: 1

Missing-assumption notes (raised by the prompt-to-IR MVP):
- No integrations could be inferred from the prompt.

## Intermediate Representation

- IR file: `workflow.ir.json`
- IR steps: 2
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

