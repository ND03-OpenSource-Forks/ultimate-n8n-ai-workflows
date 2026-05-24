# Catalog

The catalog is the indexed, machine-readable view of the workflows held in this repository.

It is the layer between the **raw workflow files** (in `workflows/`, `automation/`, and other framework folders) and the higher-level layers planned on top — the LLM Wiki, the validator, the repair engine, and the prompt-to-workflow generator.

## What lives here

- `workflows.index.json` — a generated index of detected workflows, conforming to [workflow-metadata.schema.json](../schemas/workflow-metadata.schema.json).

The index is produced by `tools/audit_workflows.py`. It is rebuilt from the source files; do not edit it by hand.

## Current scope

For the V0 foundation pass, the catalog focuses on **n8n** workflow files (the initial dataset that ships with this repository). Other framework importers (Dify, LangGraph, Node-RED, Make, etc.) are planned — see [docs/supported-frameworks.md](../docs/supported-frameworks.md).

## Index entry shape

Each entry includes, at minimum:

- `id` — stable identifier derived from the source path
- `title` — workflow display name
- `framework` — source framework (currently `n8n` for indexed entries)
- `sourcePath` — relative path inside this repository
- `detectedIntegrations` — node types / service names extracted from the file
- `triggerType` — best-guess trigger classification (`webhook`, `cron`, `manual`, `event`, `unknown`)
- `riskLevel` — `low` / `medium` / `high` / `unknown`
- `status` — `raw` / `indexed` / `needs-review` / `validated` / `broken` / `repaired` / `deprecated`

See the [metadata schema](../schemas/workflow-metadata.schema.json) for the authoritative definition.

## Honest limitations

- Trigger and integration detection is heuristic, not semantic.
- `riskLevel` is a coarse signal based on the presence of code/function nodes, webhooks, and credential references — it is **not** a security audit.
- A `status` of `indexed` means "the file was parsed and catalogued", not "the workflow has been tested".
