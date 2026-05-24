# Supported Frameworks

This document is the honest, current status of framework support. It is intentionally conservative. "Planned" means the design accommodates this framework but there is no code yet. "Future research" means we have not yet committed to the design.

| Framework | Status | What exists today |
|---|---|---|
| **n8n** | initial source library / initial tooling | The bulk of the workflow collection. Heuristic classification by the audit tool. No dedicated importer yet — classification happens inside `tools/audit_workflows.py`. |
| **Dify** | planned | None. IR mapping notes only — see [framework-guides](../wiki/framework-guides/README.md). |
| **LangGraph** | planned | None. Importing requires parsing code rather than static files; design discussion only. |
| **Node-RED** | planned | None. IR mapping notes only. |
| **Make** | planned | None. Importing requires either exported JSON or scenario manifests. |
| **Zapier (MCP / action plans)** | planned | None. Triggers and actions differ enough from event-graph frameworks to need separate IR work. |
| **Pipedream** | planned | None. |
| **Airflow** | future research | None. Different problem domain (durable data pipelines); may live in a separate IR. |
| **Temporal** | future research | None. Different problem domain (durable execution); same caveat as Airflow. |

## What "supported" will mean

When a framework moves from "planned" to "supported", at minimum it gets:

1. A documented IR mapping in [`wiki/framework-guides/`](../wiki/framework-guides/README.md).
2. An importer under `tools/` that produces a valid Universal Workflow IR document from native files.
3. An exporter under `tools/` that produces a native file from an IR document.
4. A small number of catalog entries with `framework: <name>` so the catalog actually reflects multi-framework support.
5. A round-trip test: import → export → diff.

Until all five are true, we will not claim support.

## What this project will not do

- Claim cross-framework support before the importers exist.
- Auto-translate workflows between frameworks without an explicit user request and review.
- Treat frameworks as interchangeable — they aren't. The IR is a *lossy projection* of each framework, not a substitute.
