# Shift Records Sync To Spreadsheet (Template)

**Category:** `homecare-admin`  
**Pattern:** `webhook-enrich-score-branch`  
**Trigger:** `webhook`  
**Risk level:** `high`  
**Slug:** `homecare-admin-shift-records-sync-to-spreadsheet`

## Purpose

Shift Records Sync To Spreadsheet: a reusable homecare administration template that receive a record to be scored via webhook and update the appropriate downstream path and respond.

## Steps overview

- Receive a record to be scored via webhook
- Enrich it from an external source
- Compute a score and branch on high vs low
- Update the appropriate downstream path and respond

## Required integrations

- `scheduling`
- `sheets`

## Credentials to configure

All credential fields use placeholder tokens. Replace before importing:

- `REPLACE_WITH_YOUR_VALUE`
- `YOUR_API_KEY`
- `YOUR_BEARER_TOKEN`
- `YOUR_CRM_ACCOUNT_ID`
- `YOUR_DATABASE_URL`
- `YOUR_EMAIL`
- `YOUR_PHONE_NUMBER`
- `YOUR_SLACK_CHANNEL_ID`
- `YOUR_WEBHOOK_URL`

## Setup notes

- Import `workflow.json` into n8n; do not enable until reviewed.
- Replace all placeholder URLs (`https://api.example.com/...`) with your real endpoints.
- Replace all placeholder body values (`REPLACE_WITH_YOUR_VALUE`) with real field mappings.
- Configure authentication on each HTTP node before activation.
- The webhook path is a placeholder; secure it (auth header or signed URL) before exposing it.
- Review the inline `code` node before running. It only contains a placeholder transform.

## Safety notes

- No real API keys, tokens, phone numbers, emails, or webhooks are embedded.
- This is a starting-point template, not a production-tested workflow.

This workflow supports administrative operations only. It does not provide medical diagnosis, treatment advice, or replace licensed clinical judgment.

## Validation status

- Structural validation: performed by `tools/validate_generated_pack.py`.
- Behavioural validation: **not performed**. The workflow has not been imported or run in n8n.
- Human review: required before importing.
