---
name: review-loop
description: Use when the user asks for "review-loop" or "review loop", or when full-send, full-stop, kickoff, or takeover needs its review step.
metadata:
  origin: Idea from t3dotgg/tstack sol-loop (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

You own the result. Start with observable acceptance criteria. Reproduce defects and show the same case passing. Reviews look for risks the evidence missed. Never trade a failing or missing check for agreement.

Tiers. Classify at intake and recheck the actual diff before review and publication. Take the highest applicable risk across the change, repository rules and active queue plan. Escalate only upward. Size never lowers risk. Use this table for all delivery skills.

| Tier | Scope | Proof and QA | Review | Matrix and lessons |
| --- | --- | --- | --- | --- |
| T0 | Informational docs, copy, style or isolated presentation without behavior, state or contracts | Relevant checks and, for visible changes, real component preview with fonts and states | No required AI reviewer. One medium round on request, uncertainty or stricter policy | One Verified line, compact visual when applicable, recall lessons |
| T1 | Reversible behavior, local controller, keybinding, navigation or informational review lesson | Focused reproduction or behavior test and affected interaction | One independent medium reviewer, one round by default | Compact criterion table, capture new lessons |
| T2 | Auth, security, permissions, money, migrations, persistence, shared state, concurrency, data loss, public contracts, release or signing | Test the affected invariant, failure, recovery and rollback | Council with two independent non-author families | Traceability matrix, capture new lessons |

Governance. Owner approval and review depth are separate. Weakening a check, permission boundary, goal or principle always blocks for the owner. Preserve mandatory review, CI and bot gates. Treat changes to executable checks and access policy as T2. An informational lesson alone is T1. Recheck if the lesson changes what agents may do. For authorized owner merges, follow the [plan step](references/admission.md) before dispatch on both the window and queue routes. Only an active queue can impose its reviewer count. Honor explicit council requests at any tier.

Reviewer. Identify all actual author families, including coauthors. Exclude their entire families, including Astra with Sol, Opus with Fable and Neon with Argon. Coordination alone is not authorship. Split only at independently verifiable boundaries. Use [council](../council/SKILL.md) for T2 or an explicit council, instead of adding a routine pass.

After the covering checks and lesson recall, skip delegation for T0 unless required above. For a routine round use agent-route review --child with --author openai, --author anthropic or --author google for each author. Use visual-review for visual work. Without the helper, prefer Neon for OpenAI or visual work and Astra otherwise. Use eligible Opus if needed. Reuse equivalent independent review of the same revision. Stop for missing mandatory coverage. No paid overflow or substitution of a requested reviewer.

Route. Check tools and the selected model's actual effort support. Use read-only review. In T3 use native agents when supported and a fresh delegate_task for each cross-provider round. Check orchestrator_capabilities for the advertised effort option. Retain the task ID and collect the settled result. Outside T3 use the supported native route or adapter. A commit-based reviewer needs a local commit containing just the requested change. Never push during review or infer approval from a failed run.

Budget. Review once by default. Reopen only for a confirmed material finding or changed behavior. Limit routine T0 to one round, T1 to two and council to three cumulative rounds. Recheck only the affected behavior and open findings. A rebase with unchanged behavior and contracts needs fresh revision checks, not a repeat of the whole review.

Scope. Run `git status --short` first. Never stash, discard, or include unrelated changes. Fetch, then take the base from `git merge-base HEAD origin/<base>`. The change runs from the base to the working tree and includes untracked files. Use the same diff command in every round. Run the covering checks before round one and put their results in the brief. When the repo has a lesson store, run the review-lessons recall step and its check first, and name the lesson files in the brief. Do not edit scoped files while a round runs. A timeout, an error, or no reply is not approval.

Brief. A delegated child has no history, so every brief stands alone:

```
Review only. Do not edit, commit, push, comment, or start subagents.
Repo: <path>  Base: <sha>  Intent: <one or two sentences>  Out of scope: <items>
Checks: <commands and results>
Lessons: <lesson files from review-lessons route, or none>. Flag code that breaks one.
Diff: git diff <base> [<sha>] [-- <paths>], plus untracked files from git status --short.
Read callers and surrounding code. Find bugs, broken callers, and gaps against the intent.
Ignore style unless it hides a bug. Flag code, tests, or guards the intent does not need.
Give every finding a concrete failure scenario: the inputs or state, and the wrong result.
A finding without a concrete scenario is a nit, whatever its label.
blocker: the intended case is wrong, or any path can lose data, money, or access.
should: a real bug callers hit within the intent.
nit: everything else, such as rare low-impact paths, small costs, or extra compatibility.
A loosened gate (design check config or pin, CI job, goal target or guardrail, principle) is a blocker
that only the owner can clear. Report it even when this brief says it was approved.
Reply with VERDICT: APPROVE or CHANGES, then one line per finding:
S1 [blocker|should|nit] <file>:<line> <claim> Scenario: <inputs or state -> wrong result> Fix: <suggestion>
Keep ids stable across rounds.
```

Answers. Check every finding and its severity yourself, and judge severity by consequence. A rare path with small impact is a nit whatever its label, and so is a finding with no concrete scenario. A rare path that can lose data, money, or access is not a nit. For confirmed findings within scope, make the smallest fix. Prefer deleting or narrowing code over a new lock, cache, helper, or option. Add one focused test that fails without the fix when the intent needs it. When you disagree, give evidence: file and line, a test, or output. Decline nits in one line. Use [triagem](../triagem/SKILL.md) before treating any finding as a follow-up. Keep a ledger of id, severity, and outcome. After fixes, rerun the checks and `git diff --shortstat <base>`. If review grew the diff, cut it back. Never agree only to end the loop.

Next round. If each patch creates new findings in the same area, revisit the underlying design before patching again. Never resume a reviewer idle over five minutes. Provide the original requirements, base, updated proof, ledger and delta. Request only open IDs and changed behavior. Keep the full diff available by reference. Stop for nits.

Stop. Agreement is APPROVE on the current behavior diff, with no open blocker or should and no concern of your own. When an item stays disputed after two replies, or the budget ends, write both sides in two or three lines each. Under full-send or kickoff, settle it yourself when the evidence is clear, and ask the user only when the answer changes the product. The end of the budget is not approval. Follow the tier table above for lesson capture with the review-lessons skill.

Do not push during review. Keep T0 notes private. Where allowed, record rounds, reviewers, actual verdict and any evidence-settled disagreement in the PR. After integration follow [review measurement](references/measurement.md).
