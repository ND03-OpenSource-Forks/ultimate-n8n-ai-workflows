# Open Workflow Library — Changelog

Honest, local development log. No release has been published.

This file follows the *spirit* of [Keep a Changelog](https://keepachangelog.com)
but the project has not cut a version. Until a release is tagged, the
only section that should grow is "Unreleased / Local development".

No workflow in this repository has been imported into n8n or executed.
No claim of production readiness, behavioural n8n validation, or full
multi-framework export is made here.

---

## [Unreleased / Local development]

Local milestones completed in this working tree, ordered roughly by
stage. See [`docs/roadmap.md`](docs/roadmap.md) and
[`docs/status.md`](docs/status.md) for the authoritative status.

### Project identity

- Repositioned the repository as **Open Workflow Library** — an open
  workflow intelligence project across frameworks, starting from an
  inherited n8n workflow collection. Old "Ultimate n8n AI Workflows"
  positioning was removed from `README.md` and is being retired from
  the remaining top-level files.

### Audit and security tooling

- `tools/audit_workflows.py` — read-only audit with redacted secret
  scanning. Builds `catalog/workflows.index.json`. Current run reports
  `possibleSecretFindings: 0` and `invalidJsonFiles: 0`.
- Secret-pattern sanitization across the collection; all matches are
  replaced with `[REDACTED]` before anything is written to disk.

### Generated workflow template pack

- `workflows/generated/open-workflow-library-v0/` — 420 deterministic
  n8n templates across 21 categories. Each template ships with
  `workflow.json`, `workflow.ir.json`, and a README. Placeholder
  credentials and placeholder URLs only.
- `tools/validate_generated_pack.py` — structural validation of the
  pack. Currently 420/420 structurally valid.

### Unified catalog, search, schema validation

- `tools/build_unified_catalog.py` — merges existing-library and
  generated-pack catalogs into
  `catalog/unified-workflows.index.json` with a deterministic quality
  score (review-prioritisation heuristic, not a correctness score).
- `tools/search_workflows.py` — keyword + filter CLI over the unified
  catalog.
- `tools/validate_schemas.py` — schema validator. Uses `jsonschema` if
  installed; falls back to a lightweight required-field check.

### Duplicate analysis

- `tools/analyze_duplicates.py` — exact-content and title-similarity
  clustering with `keep` / `review` / `candidate-for-dedupe`
  recommendations. Nothing is auto-deleted.

### Repair proposals

- `tools/propose_repairs.py` — emits human-reviewable repair proposals
  against `schemas/repair-proposal.schema.json`. Capped at 500
  proposals. Never auto-applied.

### Prompt-to-IR MVP

- `tools/prompt_to_ir.py` — deterministic keyword-rule classifier that
  turns a prompt into a draft Universal Workflow IR. **Not LLM-backed.**

### IR-to-n8n exporter

- `tools/export_ir_to_n8n.py` — IR JSON → n8n workflow JSON with a
  conservative node whitelist and placeholders only.

### Static n8n validator

- `tools/validate_n8n_workflow.py` — structural n8n compatibility
  checker. **Static only — does not import into n8n and does not
  execute any node.**

### Prompt-to-n8n proof loop

- `tools/prompt_to_n8n.py` — orchestrator that produces a per-prompt
  proof folder under `reports/runtime-proof/<slug>/` containing the
  IR, n8n JSON, validation result, and proof README.
- `tools/propose_runtime_repair.py` — runtime repair proposals from
  validation output. Never auto-applied.

### Learning events

- `tools/create_learning_event.py` — captures learning events from
  validation/repair against `schemas/learning-event.schema.json`.
  Events are *evidence*. No autonomous promotion into curated wiki
  rules.

### Review queue

- `tools/build_review_queue.py` — aggregates everything needing human
  review (repair proposals, learning events, duplicates, validation
  failures). Nothing is auto-approved.

### GitHub templates / security / contribution hardening

- `SECURITY.md` — reporting paths, leaked-credentials handling, known
  safety boundaries.
- `.github/ISSUE_TEMPLATE/bug_report.yml`,
  `.github/ISSUE_TEMPLATE/workflow_submission.yml`,
  `.github/ISSUE_TEMPLATE/feature_request.yml`,
  `.github/PULL_REQUEST_TEMPLATE.md` — structured templates with
  redaction reminders and overclaiming checks.
- `CONTRIBUTING.md` — rewritten to match the actual toolchain.
- `.gitignore` — Python / local dev artefacts.
- `docs/demo.md`, `docs/review-queue.md`, `docs/roadmap.md`,
  `docs/maintainer-release-checklist.md`, `docs/status.md`,
  `docs/license-note.md` — public-facing documentation set.
- `tools/audit_public_claims.py` — scans docs for overclaiming
  language ("production-ready", "fully autonomous", "self-healing",
  "certified", etc.).
- `tools/final_readiness_check.py` — single-command orchestrator for
  the maintainer release checklist's hard gates.

### Final pre-push cleanup

- Retired stale "Ultimate n8n AI Workflows" positioning from this file
  and from `roadmap.md`. The top-level `roadmap.md` is now a short
  pointer that mirrors `docs/roadmap.md`.
- `LICENSE` normalized to standard MIT. Previous non-standard clauses
  (modification marking, commercial-use attribution, name endorsement,
  trailing scope paragraph) were removed; copyright line kept as
  `Copyright (c) 2024 Sayed Allam`. See
  [`docs/license-note.md`](docs/license-note.md).

---

## Honest limitations (still applicable)

- **No behavioural n8n execution has been performed by this
  repository.** All validation is static. No workflow has been
  imported into n8n; no node has been executed.
- **No external API has been called** by any tool in this repository.
- **No production-readiness claim** is made for any tool, workflow,
  template, or pack.
- **No full multi-framework export** exists. Only n8n export is
  implemented. Dify and LangGraph exporters are planned;
  Make / Zapier are documented but not built.
- **No autonomous self-improvement.** Learning events are evidence;
  promotion to curated wiki rules requires a human PR.
- **No regulatory compliance** claim (HIPAA, SOC 2, GDPR, etc.).
- The deterministic quality score in the unified catalog is a
  review-prioritisation heuristic, not a correctness score.

---

## Versioning

No version has been released. When a version is cut, it will follow
[Semantic Versioning](https://semver.org).
