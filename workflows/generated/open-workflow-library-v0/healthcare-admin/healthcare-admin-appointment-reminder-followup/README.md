# Appointment Reminder Follow-Up (Template)

**Category:** `healthcare-admin`  
**Pattern:** `schedule-digest-format`  
**Trigger:** `cron`  
**Risk level:** `medium`  
**Slug:** `healthcare-admin-appointment-reminder-followup`

## Purpose

Appointment Reminder Follow-Up: a reusable healthcare administration template that run on a recurring schedule and send the digest when there is content, otherwise stop.

## Steps overview

- Run on a recurring schedule
- Fetch and filter items for the digest
- Format a human-readable digest
- Send the digest when there is content, otherwise stop

## Required integrations

- `scheduling`
- `email`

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
- Review the inline `code` node before running. It only contains a placeholder transform.

## Safety notes

- No real API keys, tokens, phone numbers, emails, or webhooks are embedded.
- This is a starting-point template, not a production-tested workflow.

This workflow supports administrative operations only. It does not provide medical diagnosis, treatment advice, or replace licensed clinical judgment.

## Validation status

- Structural validation: performed by `tools/validate_generated_pack.py`.
- Behavioural validation: **not performed**. The workflow has not been imported or run in n8n.
- Human review: required before importing.
