---
name: review
description: Use when asked to review a diff, branch, or PR before it ships.
---

Read the diff and surrounding code. Check correctness, security, regressions, needless abstractions, duplication, and unjustified changes or tests. A new test is justified only when it clears the keep bar in your global instructions; name the fix for one that does not: delete it or fold it into an existing case. When you ask for a test, name the regression it catches and why the existing checks miss it. When the repo has a lesson store, read the lessons the review-lessons recall step lists for the diff, and flag code that breaks one. Use relevant existing validation evidence tied to the reviewed revision. A reviewer running in a read-only lane or subagent stays read-only and asks for missing checks to run in a separate writable worker.

When asked to review a PR or diff, review it yourself. Do not delegate it automatically or add a review of the review. For implementation reviews, follow [review-loop](../review-loop/SKILL.md) for tier, author-family independence, model, effort, and round limits; sensitive T2 risks use [council](../council/SKILL.md) with Opus 5.6 as the default Anthropic seat (Fable on explicit request only). Honor explicit user reviewer requests within independence rules. Never let a Claude model review code authored by Claude.

Give each reviewer requirements, the diff, and validation evidence before sharing the author rationale or other reviewers' findings. The lead verifies disagreements through code or focused tests, not votes; two reviews are not a mandatory two-approval gate.

Record the reviewed revision, including any uncommitted diff, and recheck only affected areas after fixes against the resulting revision. Report supported findings by severity with file and line, impact, and a concrete fix. Include useful simplifications as findings, not a required empty section. State missing evidence or review limits. If there are no findings, say so briefly. Do not restate the diff or add praise.
