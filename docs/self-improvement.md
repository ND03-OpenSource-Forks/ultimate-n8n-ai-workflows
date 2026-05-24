# Human-Reviewed Self-Improvement

This document describes how Open Workflow Library is intended to learn from validation failures, repair attempts, and accepted improvements — **without** autonomous mutation.

Strong claims first, before anyone misreads the rest of the doc:

- **No silent mutation.** Tools in this repo do not modify workflow files based on their own conclusions.
- **No unreviewed self-modification.** Learning events do not promote themselves into repair rules or wiki entries.
- **Learning events are evidence, not changes.** They record what happened; humans decide what, if anything, the project does about it.

## Why this matters

A self-modifying workflow library that "improves itself" would in practice be a workflow library that quietly rewrites itself until nobody trusts it. The wins from autonomous improvement are rarely worth the trust cost. We'd rather have a slower loop that humans can read.

## The loop

```
        +-------------------+
        |  Generate / Run   |
        +---------+---------+
                  |
                  v
        +---------+---------+
        |    Validate       |
        +---------+---------+
                  |
       failure   /         \  success
                v           v
        +---------+         +-----------------+
        | Detect  |         | Optional: record|
        | failure |         | a "this worked" |
        +----+----+         |  observation    |
             |              +-----------------+
             v
        +----+----+
        | Diagnose|
        +----+----+
             |
             v
   +----------------------+
   | Learning event       |   (schemas/learning-event.schema.json)
   |  - failureType       |
   |  - rootCause         |
   |  - proposedRule      |
   |  - confidence        |
   |  - evidence          |
   |  - humanReviewStatus = pending
   +----------+-----------+
              |
              v
        +----------------+
        | Human review   |
        +----+------+----+
             |      |
   approved  v      v  rejected
   +------------+   +-----------+
   | Promote to |   | Archive   |
   | wiki /     |   | with note |
   | repair-rule|   +-----------+
   +-----+------+
         |
         v
   +-----------+
   | Wiki/rules|
   | updated   |
   +-----------+
```

## Sources of learning events

- **Validation** — a workflow failed schema or behavioural validation.
- **Generation** — a generated workflow was invalid or wrong.
- **Repair attempts** — a repair proposal was accepted; we record what worked.
- **Human reports** — a maintainer or user files a structured failure case.
- **CI** — a regression in tooling produced a class of failures worth recording.

## What a learning event is allowed to do

A learning event can:

- describe what failed and why;
- propose a candidate rule or wiki entry;
- carry evidence (logs, validation errors, references) — with secret-like values redacted;
- accumulate alongside other events about the same failure class.

A learning event **cannot**:

- mutate a workflow file;
- mutate a wiki entry;
- mutate a repair rule;
- mark itself as applied.

The only way `appliedToWiki` becomes `true` is by a human change to a wiki file.

## Review process

1. Learning events are written to a designated location (`reports/learning-events/` once that path lands).
2. A maintainer reviews each event:
   - is the root cause correct?
   - is the proposed rule a good idea, or is it overfit to one workflow?
   - does the wiki already cover this?
3. Approved events lead to a separate PR that edits the wiki or repair rules.
4. The original event is updated to `humanReviewStatus: approved` and (if relevant) `appliedToWiki: true`, then archived.

This is intentionally a manual cadence in V1. Tooling that streamlines the review (a CLI to triage events, a board view) is a follow-on effort.

## What we will not build

- A daemon that watches workflow runs and rewrites them.
- A reinforcement-learning loop that updates the wiki without review.
- A confidence threshold above which proposals auto-merge.

These all sound efficient. They all destroy the property that makes the wiki worth reading: that it represents collective, reviewed knowledge — not whatever the latest model run thought.
