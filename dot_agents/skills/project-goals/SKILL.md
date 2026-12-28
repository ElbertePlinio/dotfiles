---
name: project-goals
description: Use to define, measure or review what success means for a project and its subsystems. Triggers include "metas do projeto", "project goals", "como sei que está bom", choosing what to work on next, and a change that may move a number in docs/goals.md.
metadata:
  origin: Idea from a post by @poteto on X (2026-12-28), written from scratch for this setup.
---

Goals live in `docs/goals.md` in the repo. They say what better means, so an agent can judge its own result. Principles say how to choose. Goals say whether it worked.

## Write

1. State the project goal in one sentence about the person who uses it.
2. List the few subsystems whose failure would break that goal. Give each one goal. Skip a subsystem that no one would act on.
3. Find a measure that already runs, such as a test, a CI job or a command. Run it now, or take a finished CI result for the same commit, and record it as the baseline with its date, version and conditions. Never estimate a baseline. Write `not measured` when there is none.
4. Propose a target from the baseline and the user's need. Mark it `proposed` until the owner accepts it. Without a baseline, write `set after the first measurement`.
5. Add a guardrail: what must not get worse while someone chases the target.

```markdown
| Subsystem | Goal | Measure | Baseline | Target | Guardrail |
| --- | --- | --- | --- | --- | --- |
```

If the workspace has a shared design system, include consistency with it as a goal. Measure it with the shared checker. For Pickforge, that is `design/design-check.sh` in pickforge-platform. If the app does not run it yet, run it on a temporary copy with a `design-system.json` that covers the interface code, and record the paths you used. List what the checker cannot see.

Avoid activity counts such as commits, issues or lines. Leave out private data and unreleased plans in a public repo.

## Use

Before a change, name the goal it serves and the guardrails it can hurt. After it, measure only those again under the same conditions. Report the before and after numbers, and say when the difference is within noise. A change that serves no goal can still be right, such as a bug fix. Say so and move on.

To choose what comes next, start with the goal furthest from its target. Then take the `not measured` goals that would hide a serious failure.

Never lower a target, change a measure or drop a guardrail to pass. Take that to the owner with the evidence. These goals authorize no work on their own.

A draft ends with the table and the open choices for the owner. The goals are done when every row has a measure that was run or says `not measured`, the owner has accepted the targets, and the repo's `AGENTS.md` points to the file in one line.
