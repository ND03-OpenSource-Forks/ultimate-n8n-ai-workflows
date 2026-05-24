# Repair Proposals

_Generated: 2026-05-24T10:34:19Z_

These are **proposals only**. No workflow files are modified by this tool. Every proposal carries `requiresHumanReview: true` and `status: "proposed"`.

## Summary

- Total proposals: **500**
- Cap per run: 500

By severity:
- `medium`: 267
- `high`: 233

By detected issue:
- `high-risk-workflow`: 233
- `inline-code-node-review`: 223
- `webhook-needs-safety-note`: 44

## Sample proposals (first 20)

| Severity | Issue | Workflow | Source |
|---|---|---|---|
| `high` | `high-risk-workflow` | `f2339d41-c7c3-5692-8bca-894447` | `workflows/generated/open-workflow-library-v0/legal-admin/legal-admin-client-intake-form-processor/workflow.json` |
| `high` | `high-risk-workflow` | `5d054596-0077-57a8-9618-2908c0` | `workflows/generated/open-workflow-library-v0/finance-admin/finance-admin-closed-account-archival/workflow.json` |
| `high` | `high-risk-workflow` | `e791df51-93bc-5d32-a223-50c8d9` | `workflows/generated/open-workflow-library-v0/legal-admin/legal-admin-closed-matter-archival/workflow.json` |
| `high` | `high-risk-workflow` | `4f35059a-1573-587f-bad9-ae4ab9` | `workflows/generated/open-workflow-library-v0/legal-admin/legal-admin-contract-sync-to-spreadsheet/workflow.json` |
| `high` | `high-risk-workflow` | `e42bed54-b3e8-53c9-ab0e-a7aed7` | `workflows/generated/open-workflow-library-v0/finance-admin/finance-admin-expense-category-auto-tagger/workflow.json` |
| `high` | `high-risk-workflow` | `581ef7dc-e897-54da-a68e-e26170` | `workflows/generated/open-workflow-library-v0/legal-admin/legal-admin-matter-area-auto-tagger/workflow.json` |
| `high` | `high-risk-workflow` | `968dfaca-4e04-500d-b3d2-e8db1b` | `workflows/generated/open-workflow-library-v0/finance-admin/finance-admin-transactions-sync-to-warehouse/workflow.json` |
| `high` | `high-risk-workflow` | `512a6400-a2af-57fd-b923-1405f7` | `workflows/generated/open-workflow-library-v0/finance-admin/finance-admin-vendor-form-processor/workflow.json` |
| `high` | `high-risk-workflow` | `1354_HTTP_Respondtowebhook_Aut` | `workflows/1354_HTTP_Respondtowebhook_Automate_Webhook.json` |
| `high` | `high-risk-workflow` | `1355_Splitout_Webhook_Automate` | `workflows/1355_Splitout_Webhook_Automate_Webhook.json` |
| `high` | `high-risk-workflow` | `1356_Code_Webhook_Import_Webho` | `workflows/1356_Code_Webhook_Import_Webhook.json` |
| `high` | `high-risk-workflow` | `1257_Code_Webhook_Automation_W` | `workflows/1257_Code_Webhook_Automation_Webhook.json` |
| `high` | `high-risk-workflow` | `1299_Code_Webhook_Automation_W` | `workflows/1299_Code_Webhook_Automation_Webhook.json` |
| `high` | `high-risk-workflow` | `1366_Wait_Code_Automation_Webh` | `workflows/1366_Wait_Code_Automation_Webhook.json` |
| `high` | `high-risk-workflow` | `1258_Splitout_Code_Automation_` | `workflows/1258_Splitout_Code_Automation_Webhook.json` |
| `high` | `high-risk-workflow` | `1283_Splitout_Webhook_Automati` | `workflows/1283_Splitout_Webhook_Automation_Webhook.json` |
| `high` | `high-risk-workflow` | `1274_Webhook_Code_Automate_Web` | `workflows/1274_Webhook_Code_Automate_Webhook.json` |
| `high` | `high-risk-workflow` | `workflow-cb441c1c9d` | `New Workflow/1093-build-a-self-hosted-url-shortener-with-a-dashboard/workflow.json` |
| `high` | `high-risk-workflow` | `1185_Telegram_Wait_Automate_We` | `workflows/1185_Telegram_Wait_Automate_Webhook.json` |
| `high` | `high-risk-workflow` | `1789_Code_Webhook_Automate_Web` | `automation/1789_Code_Webhook_Automate_Webhook.json` |

## Process

1. Each proposal is a row in `reports/repair-proposals.json`.
2. A maintainer reviews each proposal and sets `status` to one of `accepted`, `rejected`, or leaves it `proposed`.
3. Only `accepted` proposals are eligible for application, and application is still a separate, manual step.
4. This tool does not amend the workflow files. It only emits proposals.

