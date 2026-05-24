# Prompt-to-Workflow (planned)

This document describes the planned prompt-to-workflow pipeline. **It is not implemented in the current foundation pass.** This file is here so the schemas, catalog, and wiki can be designed against a concrete target shape.

If you came here expecting a CLI that takes a prompt and gives you a workflow file: that does not exist yet.

## Goal

Given a natural-language description of an automation, produce a workflow file for a target framework (initially n8n) that:

- uses real, existing node types and integrations,
- conforms to the framework's file format,
- passes validation, and
- includes a record of what was retrieved and decided along the way (so the result is reviewable).

The non-goal is "produce a workflow file regardless of whether it works." Generators that hallucinate plausible-but-fictional node types are worse than no generator at all.

## Pipeline

```
User prompt
   │
   ▼
1. Requirement extraction
   │     - goal, triggers, integrations, inputs, outputs, constraints
   ▼
2. Retrieval
   │     - catalog/workflows.index.json (similar existing workflows)
   │     - wiki/patterns (reusable patterns)
   │     - wiki/integrations (per-service playbooks)
   ▼
3. Pattern selection
   │     - choose a top-level pattern (e.g. idempotent webhook ingress)
   │     - choose per-step patterns (retry, chunking, etc.)
   ▼
4. Universal Workflow IR assembly
   │     - conforms to schemas/workflow-ir.schema.json
   │     - integrations and credentials declared, not assumed
   ▼
5. Validation
   │     - schema-level: IR validates against the schema
   │     - semantic: declared integrations exist, credentials are named, no dangling refs
   ▼
6. Repair proposal (if validation fails)
   │     - emit schemas/repair-proposal.schema.json document
   │     - PAUSE for human review
   ▼
7. Framework export
         - run the target-framework exporter
         - produce a native workflow file
         - re-validate the exported file (round-trip check)
```

## Where each piece comes from

- **Requirement extraction**: LLM, with the prompt + a fixed extraction schema. The output is a structured "requirements" object — not free text.
- **Retrieval**: deterministic. The catalog is small enough to search directly; the wiki is small enough to embed once and search by similarity. No vendor lock-in.
- **Pattern selection**: rule-based on the extracted requirements, with LLM tie-breaking only when multiple patterns apply equally.
- **IR assembly**: LLM, but constrained — the model is asked to produce JSON conforming to the IR schema, and the result is schema-validated before anything else looks at it.
- **Validation**: pure code. No LLM in the loop.
- **Repair proposal**: the same repair engine used on existing workflows.
- **Framework export**: pure code. One exporter per framework.

## What this gets us

- **Grounded generation.** The model can only refer to integrations that appear in the catalog or the wiki. Hallucinated node types are caught at validation time, not at runtime.
- **Reviewability.** Every step's input and output is structured; the result can be inspected without re-running the generator.
- **Reusability.** The same IR, validator, and repair engine power both "generate a new workflow" and "fix this existing one."

## Honest status

Today, none of the pipeline steps are implemented. The contribution this foundation pass makes is the **schemas, catalog seed, and wiki structure** that the pipeline will use as input. Building the pipeline itself is a follow-on effort, and not a small one.

Until the pipeline is implemented and validated:

- We will not claim prompt-to-workflow generation works.
- We will not claim partial implementations work end-to-end.
- The roadmap will track each pipeline step separately so progress is visible.
