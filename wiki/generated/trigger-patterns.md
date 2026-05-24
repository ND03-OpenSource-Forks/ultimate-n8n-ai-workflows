<!--
Generated seed notes for human review. Not automatically promoted rules.
Produced by tools/build_wiki_seed.py from catalog/unified-workflows.index.json.
-->

# Trigger Patterns (Seed)

_Generated: 2026-05-24T10:34:20Z_

Distribution of trigger types in the unified catalog and where each is most common.

| Trigger | Workflows | Top categories |
|---|---:|---|
| `manual` | 1163 | `ai-agents`(502), `automation`(355), `workflows`(117), `New Workflow`(29), `data-integration`(28) |
| `unknown` | 808 | `ai-agents`(360), `automation`(308), `workflows`(90), `data-integration`(20), `New Workflow`(9) |
| `webhook` | 593 | `ai-agents`(185), `automation`(146), `workflows`(31), `legal-admin`(10), `finance-admin`(10) |
| `cron` | 569 | `ai-agents`(221), `automation`(121), `workflows`(48), `data-integration`(14), `New Workflow`(11) |
| `email` | 32 | `ai-agents`(12), `automation`(10), `workflows`(8), `communication`(2) |
| `interval` | 16 | `ai-agents`(8), `data-integration`(3), `workflows`(2), `automation`(2), `api-webhooks`(1) |

Use this as input when deciding which trigger patterns to document next under `wiki/patterns/`. Heavy webhook usage suggests prioritising the **idempotent webhook ingress** pattern; heavy cron usage suggests prioritising **bounded retry with backoff** and digest-style aggregation patterns.

