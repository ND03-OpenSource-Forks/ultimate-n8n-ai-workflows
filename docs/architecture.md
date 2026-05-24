# Architecture

This document describes the layers of Open Workflow Library and how they fit together. It is intentionally separated from implementation status: see [supported-frameworks.md](supported-frameworks.md) for what actually exists today.

## Overview

```
                          +-------------------------+
                          |  Prompt-to-Workflow     |
                          |  Generator (planned)    |
                          +-----------+-------------+
                                      |
                                      v
+---------------+   +-----------------+-----------------+   +---------------+
|   Library     |-->|        Universal Workflow IR     |-->|  Exporters    |
|   (raw files) |   |  (schemas/workflow-ir.schema)    |   |  (framework)  |
+---------------+   +-----------------+-----------------+   +---------------+
        ^                             |
        |                             v
+-------+-------+           +---------+----------+
|   Catalog     |<----------+   Validators &     |
|   (indexed)   |           |   Repair Engine    |
+---------------+           +---------+----------+
        ^                             |
        |                             v
+-------+-------+           +---------+----------+
|   LLM Wiki    |<--------- |  Learning Events   |
|   (knowledge) |  promote  |   (evidence)       |
+---------------+   ----->  +---------+----------+
                                      |
                                      v
                            +---------+----------+
                            |  Human Review Gate |
                            +--------------------+
```

The arrows describe data flow. Every loop that could mutate the repository passes through the **Human Review Gate**.

## Layers

### Library Layer

Raw workflow files in their original format, organised by framework and category. Currently this is the n8n collection under `workflows/`, `automation/`, and the other top-level domain folders that shipped with the repository.

The library layer is the **source of truth for source files**. The catalog and wiki are derived from it; the library never derives from them.

### Catalog Layer

A machine-readable index of the library. Each entry conforms to [`workflow-metadata.schema.json`](../schemas/workflow-metadata.schema.json) and includes detected integrations, trigger type, credentials required, risk level, and status.

The catalog is produced by `tools/audit_workflows.py` and stored as `catalog/workflows.index.json`. It is checked in so consumers don't need to re-run the audit before searching the catalog.

### Framework Importers

Per-framework code that reads native workflow files and emits a Universal Workflow IR document. Importers are isolated: each one only needs to know its own framework's file shape.

Currently only n8n classification exists (inside the audit tool). Dedicated importers per framework are on the roadmap.

### Universal Workflow IR

A framework-agnostic representation of a workflow, defined by [`workflow-ir.schema.json`](../schemas/workflow-ir.schema.json). The IR carries enough structure (steps, kinds, parameters, integrations, credentials, inputs, outputs) for validators, the repair engine, and the prompt-to-workflow generator to reason about workflows without caring which framework they came from.

Design constraints:

- **Round-trippable** where possible. Importers preserve framework-specific node types in `frameworkNodeType` so the exporter can reproduce the original where the IR is insufficient.
- **Extensible.** The IR uses `additionalProperties: true` at the document level so frameworks can attach metadata that doesn't fit the core schema, without forking the schema.
- **Not over-specified.** The IR captures what the wiki and the validator need; it does not try to be the union of every framework's expressiveness.

### Validators

Two layers:

1. **Schema-level validation** — does the IR document conform to the schema? Does the source file parse? Are referenced credentials declared?
2. **Behavioural validation** — does the workflow do what it claims? Where possible, validators dry-run the workflow against mocked integrations. This is a roadmap item.

Validators emit results that update the catalog entry's `status` and `validationStatus`.

### Repair Engine

Given a workflow that fails validation, the repair engine matches detected failures against repair rules (see [`wiki/repair-rules/`](../wiki/repair-rules/README.md)) and emits a [`repair-proposal`](../schemas/repair-proposal.schema.json) document.

**The repair engine never mutates workflow files directly.** Proposals are written to `reports/`. A human reviewer decides whether to accept, and only then is the proposed patch applied to the workflow file (by a separate apply step or by a contributor manually).

### Prompt-to-Workflow Generator

Given a natural-language goal, the generator:

1. Extracts requirements from the prompt.
2. Retrieves relevant catalog entries and wiki content.
3. Selects patterns and integrations.
4. Assembles a Universal Workflow IR.
5. Runs validators against the IR.
6. If invalid, emits a repair proposal and pauses for review.
7. If valid, runs an exporter to produce a framework-native workflow file.

This pipeline is documented in [prompt-to-workflow.md](prompt-to-workflow.md). It is **not** implemented yet.

### Exporters

The reverse of importers: take a Universal Workflow IR and produce a framework-native workflow file. Each exporter knows one framework. Like importers, they are isolated.

### LLM Wiki

A human-and-LLM-readable knowledge base organised into:

- patterns
- integrations
- repair-rules
- failure-cases
- framework-guides

The wiki is **retrieved against** by the prompt-to-workflow generator and the repair engine. It is **written to** by humans, with input from approved learning events.

### Learning Events

Structured evidence captured when a workflow fails validation, a generated workflow misbehaves, or a repair attempt produces a meaningful outcome. Each event conforms to [`learning-event.schema.json`](../schemas/learning-event.schema.json).

Learning events are inputs to the wiki and the repair-rules library — but only via review. See [self-improvement.md](self-improvement.md).

### Human Review Gate

The single chokepoint between automated outputs and the repository's authoritative content (workflows, wiki, repair rules). Repair proposals, learning events, and any rule promotion pass through it. The gate is currently implemented as "a human opens a PR after reading the proposal"; the tooling around it is part of the roadmap.

## Boundaries

- **The catalog is derived, not authoritative.** Anything in `catalog/` can be rebuilt from `workflows/`.
- **The wiki is authoritative.** It is human-written content and lives in version control.
- **Reports are transient.** Anything in `reports/` can be regenerated by re-running the tool that produced it.
- **Schemas are authoritative.** Tools and importers conform to them, not the other way round.
