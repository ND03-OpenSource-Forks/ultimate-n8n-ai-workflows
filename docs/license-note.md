# License Note

This page records the project's license decision and the change to the
`LICENSE` file. It is **not legal advice.** It is a maintainer-facing
note about the text on disk.

## Decision

The maintainer selected the **standard MIT License** for this
repository.

## What changed

The `LICENSE` file has been **normalized to standard MIT text.**

- Path: [`LICENSE`](../LICENSE).
- Header: `MIT License`.
- Copyright line: `Copyright (c) 2024 Sayed Allam`.
- Body: standard MIT grant, permission-notice clause, and warranty
  disclaimer — and nothing else.

## Previous extra clauses (removed)

The earlier version of the file claimed to be MIT but added clauses
that go beyond standard OSI MIT. These have been **removed**:

1. A "modifications must be clearly marked and documented" clause.
2. A "commercial use requires attribution to the original author"
   clause.
3. A "name cannot be used to endorse derivative works without prior
   written permission" clause.
4. A trailing "for avoidance of doubt" paragraph extending the license
   to all workflows, templates, and documentation in the repository.

The current `LICENSE` file no longer contains any of those clauses.
The standard MIT permission notice already covers what needs to be
covered for an open-source repository.

## Effect

- License detectors that look for standard MIT text now match.
- Consumers who require strict OSI-MIT compliance can rely on the file.
- No additional attribution or modification-marking obligations apply
  beyond the standard MIT permission-notice requirement.

## What this page does not do

- It does not assert that any specific clause is or is not legally
  enforceable.
- It does not interpret the standard MIT terms for any specific
  jurisdiction.
- It does not provide legal advice. Consult a lawyer if needed.
