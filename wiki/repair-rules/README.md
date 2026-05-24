# Repair Rules

Candidate rules used by the repair engine. Each rule describes a detectable problem in a workflow and a proposed fix.

**Important.** These rules are *candidates*. The repair engine is not implemented in this foundation pass. When it is, rules will be applied as **proposals** written to `reports/` (conforming to [repair-proposal.schema.json](../../schemas/repair-proposal.schema.json)) and only persisted after human review. See [docs/self-improvement.md](../../docs/self-improvement.md) for the design.

## Rule shape

Each rule has:

- **id** — stable identifier (kebab-case).
- **applies to** — framework(s) the rule is meaningful for.
- **detect** — the pattern in the workflow file that triggers the rule.
- **propose** — the proposed change.
- **severity** — `low` / `medium` / `high` / `critical`.
- **why** — the reasoning, ideally referencing a [failure case](../failure-cases/) or pattern.

## Currently documented rules

### `n8n-http-missing-timeout`

- **Applies to:** n8n
- **Detect:** an `n8n-nodes-base.httpRequest` node with no `options.timeout` set.
- **Propose:** set `options.timeout` to `30000` ms (or another sensible default depending on the integration).
- **Severity:** medium.
- **Why:** workflows that hang on an upstream call hold workflow runner slots indefinitely. See [bounded retry pattern](../patterns/README.md#bounded-retry-with-backoff).

### `n8n-webhook-missing-response`

- **Applies to:** n8n
- **Detect:** a workflow whose trigger is `n8n-nodes-base.webhook` with no `respondWith` configured *and* no `Respond to Webhook` node downstream.
- **Propose:** add an explicit `Respond to Webhook` node returning `200` after the side-effecting branch.
- **Severity:** medium.
- **Why:** the default behaviour returns the workflow's last node output as the response. This leaks internal data and changes if the workflow is reorganised.

### `n8n-credentials-inline`

- **Applies to:** n8n
- **Detect:** a string value inside a workflow file that matches a credential-like pattern (long random tokens, `Bearer ...`, `sk-...`, etc.) outside of n8n's `credentials` reference block.
- **Propose:** replace the literal with a credential reference; flag for **manual** review before applying.
- **Severity:** **critical**.
- **Why:** inline secrets are a leak. The repair engine must never auto-rotate or auto-publish a workflow that contained one — only flag it.

### `n8n-no-error-branch`

- **Applies to:** n8n
- **Detect:** workflow with one or more network-touching nodes and no Error Trigger or error workflow configured.
- **Propose:** add an error-handling branch that logs to a designated channel and (optionally) routes the payload to a retry queue.
- **Severity:** low.
- **Why:** silent failures are the hardest bugs to find in long-running automations.

---

**This list is intentionally small.** Real repair rules should be backed by [failure cases](../failure-cases/) and validated. Adding a rule without evidence is how repair engines start "fixing" workflows that were not broken.
