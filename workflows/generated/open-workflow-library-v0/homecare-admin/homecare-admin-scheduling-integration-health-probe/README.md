# Scheduling Integration Health Probe (Template)

**Category:** `homecare-admin`  
**Pattern:** `webhook-form-crm-create`  
**Trigger:** `webhook`  
**Risk level:** `medium`  
**Slug:** `homecare-admin-scheduling-integration-health-probe`

## Purpose

Scheduling Integration Health Probe: a reusable homecare administration template that receive form submission via webhook and respond with created or missing-fields status.

## Steps overview

- Receive form submission via webhook
- Normalize the payload and check required fields
- On valid input, create a CRM record and notify the owner
- Respond with created or missing-fields status

## Required integrations

- `scheduling`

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

## Safety notes

- No real API keys, tokens, phone numbers, emails, or webhooks are embedded.
- This is a starting-point template, not a production-tested workflow.

This workflow supports administrative operations only. It does not provide medical diagnosis, treatment advice, or replace licensed clinical judgment.

## Validation status

- Structural validation: performed by `tools/validate_generated_pack.py`.
- Behavioural validation: **not performed**. The workflow has not been imported or run in n8n.
- Human review: required before importing.
