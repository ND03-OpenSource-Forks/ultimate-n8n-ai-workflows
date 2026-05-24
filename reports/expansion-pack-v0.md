# Expansion Pack V0 — Validation Report

_Generated: 2026-05-24T10:35:11Z_  
_Pack: `open-workflow-library-v0`_  
_Pack dir: `workflows/generated/open-workflow-library-v0`_

## Summary

| Metric | Value |
|---|---:|
| Total workflow folders | 420 |
| Valid workflow.json files | 420 |
| Workflows with IR file | 420 |
| Workflows with README | 420 |
| Duplicate slugs | 0 |
| Duplicate IDs | 0 |
| Secret-like findings | 0 |
| Structural failures | 0 |
| Metadata failures | 0 |
| Catalog count | 420 |

## Per-category counts

| Category | Count |
|---|---:|
| `ai-agents` | 20 |
| `content-social` | 20 |
| `customer-success` | 20 |
| `customer-support` | 20 |
| `data-engineering` | 20 |
| `devops` | 20 |
| `ecommerce` | 20 |
| `education` | 20 |
| `finance-admin` | 20 |
| `healthcare-admin` | 20 |
| `homecare-admin` | 20 |
| `hr-recruiting` | 20 |
| `internal-tools` | 20 |
| `it-ops-security` | 20 |
| `legal-admin` | 20 |
| `logistics-operations` | 20 |
| `marketing` | 20 |
| `project-management` | 20 |
| `real-estate` | 20 |
| `saas-ops` | 20 |
| `sales` | 20 |

## Risk distribution

| Risk | Count |
|---|---:|
| `high` | 84 |
| `medium` | 336 |

## Pattern distribution

| Pattern | Count |
|---|---:|
| `manual-sample-transform-store` | 63 |
| `schedule-digest-format` | 42 |
| `schedule-fetch-aggregate` | 63 |
| `schedule-status-alert` | 42 |
| `webhook-enrich-score-branch` | 42 |
| `webhook-form-crm-create` | 63 |
| `webhook-idempotent-action` | 42 |
| `webhook-intake-validate` | 63 |

## Validation gates

| Check | Pass |
|---|:--:|
| `minWorkflowsMet` | YES |
| `noMissingFiles` | YES |
| `noInvalidJson` | YES |
| `noDuplicateIds` | YES |
| `noDuplicateSlugs` | YES |
| `noSecretFindings` | YES |
| `noStructuralFailures` | YES |
| `noMetadataFailures` | YES |
| `catalogConsistent` | YES |

**Overall:** ALL CHECKS PASSED

## Validation limitations

- This validator checks structure, metadata, and secret patterns.
- It does **not** import the workflows into n8n or execute them.
- A passing report is not a guarantee that any workflow runs successfully.
- Human review is still required before importing into a live n8n instance.

## Recommended review process

1. Skim the category-level READMEs.
2. Pick a representative workflow per pattern; import into a sandbox n8n instance.
3. Replace placeholder URLs and credentials with non-production credentials.
4. Execute the workflow against a sandbox endpoint and capture observed behaviour.
5. File issues for any workflow whose IR or n8n JSON does not run as documented.

