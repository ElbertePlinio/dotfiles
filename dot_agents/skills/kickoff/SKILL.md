---
name: kickoff
description: Use when the user runs /kickoff or says "kickoff", or asks to take a GitHub issue or a request from start to merge.
---

When the repo's `AGENTS.md` defines its own ticket flow, follow that flow and not this skill.

Take the issue or request in $ARGUMENTS, or in the user's message when that is empty, to a merged PR and a closed issue. If neither names one, ask what to kick off with the question tool. Kickoff is full-send plus issue tracking, a QA pass, and a visual report. It is the user's standing opt-in for the Workflow tool, for filing issues, and for merging PRs that pass the gate. It never tags, releases, publishes packages, or dispatches workflows. If the request also says "full stop", follow the full-stop skill at the end instead of merging.

Intake. Resolve the target repo and read its `AGENTS.md`. For an issue, read the body and comments. For a request without an issue, search open and recently closed issues first with `gh issue list --state all --search ...`. If one matches, add the new details and an updated checklist to it. Otherwise create an issue with a problem statement, acceptance criteria, and a checklist. In a public repo, leave out details of private projects. Work on a branch from a fresh `origin/main` in `~/Projects/.worktrees/<repo>/<branch>`. Never use `git stash`.

Plan and size. Identify ownership, verification and risk. Execute directly unless independent workers help. Follow the shared routing policy for model and effort. Check available tools and access. Explain each assignment. Give workers separate files, examples, scope, tests and validation commands. Preserve others' work. Forbid `gh workflow run`, `gh release`, `npm publish`, `git tag` and `sudo`. Workers own focused tests. The lead runs full checks and integration.

Then follow the full-send skill from its proof step, with these additions.

QA pass. Proof includes a device pass whenever there is something to drive: UI, CLI output, installers, or app behavior. Follow the device-pass skill, and use an isolated PickLab session for desktop apps, never the live desktop. Cover the happy path and the edge cases that matter: empty, invalid, and boundary input, errors, cancellation, reload or restart persistence, and narrow viewports. Skip it only when nothing can be driven, such as a pure refactor, docs, or CI config, and say why in the PR. Fix a defect in this PR and rerun its journey. Run independent QA during review.

Review. Follow [review-loop](../review-loop/SKILL.md) for the risk and authorship decision before publication. Keep the repository's review rules. Recheck only affected behavior on the final revision. Never merge with missing required evidence.

PR. Use file-pr with `Closes #N`, after you check that N is the issue you finish. Add a traceability matrix with one row per acceptance criterion or checklist item: requirement, how it was verified, scenario with edge cases, result, and an evidence link. Keep evidence outside the repo.

Follow-ups. Anything found outside this issue's scope becomes a new issue: a bug, missing feature, flaky test, or debt the change did not cause. Search for a duplicate first and comment on it if one exists. Say where you found it and link the PR. Do not fix it in this PR.

Merge gate. Use full-send's gate, plus these conditions: the issue checklist is complete, and the QA pass succeeded or its skip is justified. Migrations, auth, Stripe, data changes, feature flags, and exported APIs need the proof full-send describes and a written rollback path, not the user. Changes to release or signing config still wait for the user. Otherwise stop only for the hard stops in your global instructions. Merge in a separate step with the repo's usual method. Retarget stacked child PRs to `main` before you merge their base with `--delete-branch`. Confirm the issue closed, update its checklist, and remove the worktree.

Report. Show the report with the report-page skill, in its layout for work that shipped: the issue it closes, the merge order, the issue states, the follow-up issues, and the evidence links. When the change has a screen, add real QA screenshots only: what the user sees, the edge cases covered, and any risk. Outside T3 Code, give the same report as text and embed the screenshots in Markdown with absolute paths. Anything that waits on the user goes through the question tool, with options and your recommendation first.
