# Learning Events: `create-a-workflow-that-checks-support-tickets-ev`

_Generated: 2026-05-24T00:48:38Z_

These are **evidence records only**. They are NOT applied to the generator,
the curated wiki, or the repair rules. Promotion requires human review.

Total: **1**

| Failure type | Confidence | Proposed rule |
|---|---:|---|
| `review-required` | 0.60 | `n8n-code-node-review-required` |

## Details

### 1. review-required

- Workflow: `d3ef2e09-5490-5795-8dd4-1512df8df6d0`
- Summary: static n8n validation warning: workflow contains 1 code node(s); flagged for review
- Root cause: generator output is structurally valid but missing a safety or completeness property
- Proposed rule (`wiki-failure-case`/`n8n-code-node-review-required`): Code nodes in generated workflows need explicit human review: confirm necessity, cap input size, log responsibly, and keep secrets out of jsCode.
- Confidence: 0.60
- Status: `pending` (`appliedToWiki=False`)

