# Public Claims Audit

_Generated: 2026-05-24T10:35:15Z_

This audit scans tracked documentation for phrases the project explicitly disclaims (e.g. 'production-ready', 'fully autonomous').

## Summary

- Files scanned: 48
- Matches total: 28
- `allowed`: 28

By phrase:
- `behaviourally validated`: 6
- `certified`: 5
- `legal advice`: 5
- `production-ready`: 3
- `financial advice`: 3
- `fully autonomous`: 2
- `self-healing`: 2
- `behaviourally tested`: 2

## Risky matches (must fix) (0)

- _none_

## Review matches (read in context) (0)

- _none_

## Allowed matches (risky phrase inside a disclaimer) (28)

- `allowed` `production-ready` — `CONTRIBUTING.md:15` — '- No "production-ready", "behaviourally validated", "fully autonomous",'
- `allowed` `fully autonomous` — `CONTRIBUTING.md:15` — '- No "production-ready", "behaviourally validated", "fully autonomous",'
- `allowed` `behaviourally validated` — `CONTRIBUTING.md:15` — '- No "production-ready", "behaviourally validated", "fully autonomous",'
- `allowed` `self-healing` — `CONTRIBUTING.md:16` — '"self-healing", "certified", or regulatory-compliance language. If'
- `allowed` `certified` — `CONTRIBUTING.md:16` — '"self-healing", "certified", or regulatory-compliance language. If'
- `allowed` `financial advice` — `SECURITY.md:64` — '- Clinical, legal, or financial advice. Workflows tagged for healthcare,'
- `allowed` `certified` — `SECURITY.md:88` — '**starting point**, not a certified system:'
- `allowed` `certified` — `docs/demo.md:159` — 'certified outputs.'
- `allowed` `legal advice` — `docs/license-note.md:4` — '`LICENSE` file. It is **not legal advice.** It is a maintainer-facing'
- `allowed` `legal advice` — `docs/license-note.md:52` — '- It does not provide legal advice. Consult a lawyer if needed.'
- `allowed` `production-ready` — `docs/maintainer-release-checklist.md:67` — '- [ ] No new "production-ready", "fully autonomous", "self-healing",'
- `allowed` `fully autonomous` — `docs/maintainer-release-checklist.md:67` — '- [ ] No new "production-ready", "fully autonomous", "self-healing",'
- `allowed` `self-healing` — `docs/maintainer-release-checklist.md:67` — '- [ ] No new "production-ready", "fully autonomous", "self-healing",'
- `allowed` `behaviourally validated` — `docs/maintainer-release-checklist.md:68` — '"behaviourally validated", "certified", or compliance-claim'
- `allowed` `certified` — `docs/maintainer-release-checklist.md:68` — '"behaviourally validated", "certified", or compliance-claim'
- `allowed` `financial advice` — `docs/maintainer-release-checklist.md:132` — '- clinical, legal, or financial advice'
- `allowed` `behaviourally validated` — `docs/roadmap.md:80` — 'Out of scope for V1; required before any "behaviourally validated"'
- `allowed` `certified` — `docs/roadmap.md:126` — 'not a certified product.'
- `allowed` `financial advice` — `docs/roadmap.md:130` — '- Clinical, legal, or financial advice. Workflows tagged for healthcare,'
- `allowed` `behaviourally validated` — `wiki/generated/runtime-proof-findings.md:49` — 'behaviourally validated" disclaimer.'
- `allowed` `behaviourally validated` — `wiki/generated/runtime-proof-findings.md:80` — '- Require a sticky note containing a "not behaviourally validated"'
- `allowed` `legal advice` — `reports/final-pre-push-cleanup-v1.md:16` — 'any file. No legal advice given.'
- `allowed` `legal advice` — `reports/final-pre-push-cleanup-v1.md:114` — 'removed. Explicitly states that the page is not legal advice.'
- `allowed` `legal advice` — `reports/final-pre-push-cleanup-v1.md:211` — 'self-improvement claim. No legal advice given.'
- `allowed` `behaviourally validated` — `reports/public-readiness-hardening-v1.md:213` — 'imported into n8n or executed. The "behaviourally validated" claim'
- `allowed` `behaviourally tested` — `reports/review-queue.md:99` — '- `medium` `generated-pack-needs-behavioural-test` — Expansion Pack V0: 420 templates, structurally valid, NOT behaviourally tested.'
- `allowed` `behaviourally tested` — `reports/runtime-proof-v1.md:65` — 'behaviourally tested. All URLs and credentials are placeholders.")'
- `allowed` `production-ready` — `reports/unified-catalog-report.md:105` — '- A high score does **not** mean the workflow is correct or production-ready.'

## Honesty notes

- This audit is regex-based and conservative. A risky-looking phrase that appears inside a disclaimer line is downgraded to `allowed`, but multi-line context is not analysed.
- A clean run is not a guarantee of accuracy in documentation. It is a guarantee that none of the listed phrases appear without an adjacent disclaimer.

