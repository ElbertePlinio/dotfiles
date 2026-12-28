---
name: review-loop
description: Use when the user asks for "review-loop" or "review loop", or when full-send, full-stop, kickoff, or takeover needs its review step.
metadata:
  origin: Idea from t3dotgg/tstack sol-loop (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

You own the change. Work with an independent reviewer until you agree or the budget ends. Fix what is right and push back on what is wrong. Keep the smallest change that meets the intent.

Tiers. This table is the single source of truth for kickoff, full-send, device-pass, file-pr, review-lessons, and routing. Classify at intake and recheck against the actual diff. Diff size never lowers the tier. Escalation is automatic and only goes up; a reviewer may escalate, never downgrade.

| Tier | Scope | Proof and QA | Review | Matrix and lessons |
| --- | --- | --- | --- | --- |
| T0 | Isolated UI, layout, copy, style, or keybinding with no shared state or contracts | Component preview with real fonts plus focused tests; no full app build, Xvfb, or one-off probes | 1 non-author reviewer at medium, 1 round, concrete bugs only | One `Verified:` line in PR, 1 native image if within 860x600; load lessons only |
| T1 | Reversible interaction, navigation, controller, or behavior without sensitive invariants | Component preview plus 1 focused isolated smoke only if OS, window manager, or pointer dependent | 1 non-author reviewer at medium, max 2 rounds, R2 delta-only | Compact 1-line-per-criterion table; capture new lessons only |
| T2 | Security, auth, permissions, money, migrations, persistence, concurrency, data loss, exported contracts, release/signing | Full device pass, failure/recovery tests, data continuity, and rollback path | Council with 2 independent families (R1 high, R2-3 medium delta-only, hard cap 3 cumulative rounds) | Full traceability matrix, capture lessons |

Reviewer. Identify every author from the actual diff. Coordination alone does not count. Exclude their entire families, including Astra with Sol, Opus with Fable and Neon with Argon. Split mixed work only at independently verifiable boundaries. For T2 work, use [council](../council/SKILL.md) instead of a routine round. Honor explicit model requests within these independence rules.

Use one independent reviewer at medium for T0 and T1. Run agent-route review --child with --author openai, --author anthropic or --author google for each author. Use visual-review for visual work. Without the helper, prefer Neon for OpenAI or visual work and Astra otherwise. Use eligible Opus if needed. Reuse a review that covers the same change. Never increase effort for an unattended merge. Stop for missing mandatory coverage. No paid overflow or substitution of a requested reviewer.

Route. Check tools and the selected model's actual effort support. Use read-only review. In T3 use native agents when supported and a fresh delegate_task for each cross-provider round. Check orchestrator_capabilities for the advertised effort option. Retain the task ID and collect the settled result. Outside T3 use the supported native route or adapter. A commit-based reviewer needs a local commit containing just the requested change. Never push during review or infer approval from a failed run.

Budget. Allow at most 1 round for T0, 2 rounds for T1, and 3 cumulative rounds for escalated or T2 work. Review the whole change once. Later rounds cover only affected behavior and open findings. Stop when only nits remain. A non-behavioral rebase that resolves conflicts outside reviewed behavior or contracts does not reopen review.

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

Next round. Start one only while budget remains and a blocker or should is open, or behavior code changed after an approval. If patching one finding keeps spawning new findings in the same area (a review spiral), pause before the next patch and step back to check whether an underlying design assumption is wrong instead of fighting finding by finding. Never resume a worker or reviewer idle for more than 5 minutes; start a fresh worker with only the diff and open findings so it does not rewrite an expired prompt cache. Send the round-one brief again with the ledger (fixed, disputed, declined, with evidence), the same base diff, and the change since the last round. Ask the reviewer to check only open ids and changed code, and to mark each old id resolved or still open with a reason.

Stop. Agreement is APPROVE on the current behavior diff, with no open blocker or should and no concern of your own. When an item stays disputed after two replies, or the budget ends, write both sides in two or three lines each. Under full-send or kickoff, settle it yourself when the evidence is clear, and ask the user only when the answer changes the product. The end of the budget is not approval. Follow the tier table above for lesson capture with the review-lessons skill.

Do not push during the loop. When you file or update the PR in a project where your global instructions allow model names, add this line to the description with the true verdict: `Reviewed with review-loop: <N> rounds with <model>. Verdict: <approved | not approved, see below>`. Keep the T0 ledger internal.
