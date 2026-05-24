# Runtime Proof: `create-a-workflow-that-receives-website-leads-sc`

_Generated: 2026-05-24T10:34:40Z_

**Static validation only — not behaviourally executed.** The exported
workflow has *not* been imported into n8n, and no nodes have been run.
All URLs and credentials are placeholders.

## Prompt

> Create a workflow that receives website leads, scores them, saves them to CRM, and alerts Slack.

## Inferred classification

- Category: `sales`
- Trigger : `webhook`
- Integrations: slack, crm
- Action steps inferred: 3

## Intermediate Representation

- IR file: `workflow.ir.json`
- IR steps: 4
- generationStatus: `planned`
- validationStatus: `needs-review`

## Exported n8n workflow

- File: `workflow.n8n.json`
- Nodes: 6
- Connections: 4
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

