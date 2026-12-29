---
name: empirical-research
description: Use to decide with evidence whether a new idea, request, tool, pattern or visual direction belongs in a project. Triggers include "vale a pena?", "queria integrar isso", "pesquisa essa ideia", a link to someone else's approach, and a proposed addition to a shared design system.
metadata:
  origin: Idea from a post by @poteto on X (2026-12-28), written from scratch for this setup.
---

Test the idea against the project's own principles and goals before building it. Popularity and a good demo are not evidence that it fits here. Split a request with several ideas and give each its own verdict.

1. Read the source itself. Separate what it shows from what it claims. If it cannot be read, say so.
2. Read `docs/principles.md`, `docs/goals.md` and the higher layers named in [design-principles](../design-principles/SKILL.md). Search the project, its issues and the existing skills for the same idea. If the project files are missing, use its `AGENTS.md` and docs, and say that the check was weaker.
3. If a written rule already forbids the idea, quote the rule and stop. No experiment is needed. Recommend drop, or adapt when a version inside the rule serves the same need. Only the owner can reopen the rule. For a visual idea, offer the comparison below as the way to challenge it.
4. Otherwise write one claim that could turn out false: "<change> moves <goal> from <baseline> to <result> without hurting <guardrail>". Before testing, set a stop condition and save enough of the available time or compute for one attempt to disprove the leading explanation.
5. Run the cheapest experiment that can disprove it, on real inputs, in a scratch folder or worktree. Compare with today's behavior under the same conditions. Repeat when results vary. For a slow path use [perf-seat](../perf-seat/SKILL.md).
6. Spend the reserved budget on a case where the leading explanation and a credible alternative predict different outcomes. For a fix, also check a nearby case the fix could break. One control can do both. A reproduced regression counts against the fix. If the control cannot run or cannot distinguish the explanations within budget, mark that claim inconclusive.
7. Give each verdict in plain language. Choose adopt, adapt, drop or inconclusive. Give the numbers, the control result, what remains untested and the principle that decided.

## Visual ideas

Taste is the owner's call, so replace steps 4 through 6 with a comparison. Show the idea next to the current version in the same scene through [afunilar](../afunilar/SKILL.md), and recommend one. Build it from the shared tokens and components. A value the system lacks may exist only in that preview. Measure what can be measured: contrast, reduced motion, frame timing, text scaling and drift from the design system.

An accepted idea goes into the shared package and catalogue first, so every app gets it. Then the app uses it. A rejected one leaves no local copy behind.

## Report

Lead with the verdict. If the task already covers writing to its issue or PR, record it there, so the same idea is not tested twice without new evidence. Otherwise the reply is the record. A verdict does not authorize the build. If the owner already asked for the integration, continue after adopt or adapt. After drop or inconclusive, ask with your recommendation first.

Done means that each idea has a verdict with its evidence, and that the scratch work you created was removed.
