---
name: review
description: Use when asked to review a diff, branch, or PR before it ships.
---

Read the diff and surrounding code. Check correctness, security, regressions, needless abstractions, duplication, and unjustified changes or tests. A new test is justified only when it clears the keep bar in your global instructions; name the fix for one that does not: delete it or fold it into an existing case. When you ask for a test, name the regression it catches and why the existing checks miss it. Use relevant existing validation evidence tied to the reviewed revision. A reviewer running in a read-only lane or subagent stays read-only and asks for missing checks to run in a separate writable worker.

When asked to review a PR or diff, review it yourself. Do not delegate it automatically or add a review of the review. Code being shipped from your own task gets independent review in a separate lane or subagent from the author. When the user requests a specific reviewer model, use it. Otherwise use lanes_models or pickforge-lanes models, or in Claude Code its own instructions: Sol reviews every change it did not write through the sol-loop skill, and Fable adds a separate review for visual, architecture or product-intent work, at medium effort for routine reviews and high only for difficult failure paths, interacting invariants or security boundaries. Sensitive risks use the council skill. In Claude Code, route selected Fable reviewers through native subagents. If Fable is unavailable, Opus 5.5 reviews in its place, unless Opus wrote the code.

Give each reviewer requirements, the diff, and validation evidence before sharing the author rationale or other reviewers' findings. The lead verifies disagreements through code or focused tests, not votes; two reviews are not a mandatory two-approval gate.

Record the reviewed revision, including any uncommitted diff, and recheck only affected areas after fixes against the resulting revision. Report supported findings by severity with file and line, impact, and a concrete fix. Include useful simplifications as findings, not a required empty section. State missing evidence or review limits. If there are no findings, say so briefly. Do not restate the diff or add praise. In T3 Code, show the findings with the report-page skill: one card per finding, with the fix or the comment as its ready-to-paste text.
