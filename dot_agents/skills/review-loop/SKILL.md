---
name: review-loop
description: Use when the user asks for "review-loop" or "review loop", or when full-send, full-stop, kickoff, or takeover needs its review step.
metadata:
  origin: Idea from t3dotgg/tstack sol-loop (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

You own the change. Work with an independent reviewer until you agree or the budget ends. Fix what is right and push back on what is wrong. Keep the smallest change that meets the intent.

Reviewer. Identify every author from the actual diff. Coordination alone does not count. Exclude their entire families, including Astra with Sol, Opus with Fable and Neon with Argon. Split mixed work only at independently verifiable boundaries. For security, auth, permissions, money, migrations, persistence, concurrency or data loss, use [council](../council/SKILL.md) instead of a routine round. Honor explicit model requests within these independence rules.

Use one routine reviewer at medium. Use high for interacting risks or unattended merge. Sol (`gpt-6.1-sol`) reviews non-OpenAI authors. When Sol is unavailable, use eligible Neon if the user allowed alternatives. Neon reviews OpenAI authors. If Neon is unavailable, use independent Fable where allowed. Add a separate Fable intent check for visual, product or architecture decisions when eligible. If Claude authored that work, use independent Neon for visual judgment and Sol for technical review. Reuse an existing review that covers the required angle. Stop for missing mandatory coverage. Never charge extra or substitute an explicitly requested reviewer silently.

Route. Check tools and the selected model's actual effort support. Use read-only review. In T3 use native agents when supported and a fresh delegate_task for each cross-provider round. Check orchestrator_capabilities for the advertised effort option. Retain the task ID and collect the settled result. Outside T3 use the supported native route or adapter. A commit-based reviewer needs a local commit containing just the requested change. Never push during review or infer approval from a failed run.

Budget. Allow at most three rounds. Review the whole change once. Later rounds cover only affected behavior and open findings. Stop when only nits remain.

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
Reply with VERDICT: APPROVE or CHANGES, then one line per finding:
S1 [blocker|should|nit] <file>:<line> <claim> Scenario: <inputs or state -> wrong result> Fix: <suggestion>
Keep ids stable across rounds.
```

Answers. Check every finding and its severity yourself, and judge severity by consequence. A rare path with small impact is a nit whatever its label, and so is a finding with no concrete scenario. A rare path that can lose data, money, or access is not a nit. When you agree, make the smallest fix. Prefer deleting or narrowing code over a new lock, cache, helper, or option. Add one focused test that fails without the fix when the intent needs it. When you disagree, give evidence: file and line, a test, or output. Decline nits and out-of-scope items in one line and list them as follow-ups. Keep a ledger of id, severity, and outcome. After fixes, rerun the checks and `git diff --shortstat <base>`. If review grew the diff, cut it back. Never agree only to end the loop.

Next round. Start one only while budget remains and a blocker or should is open, or behavior code changed after an approval. If patching one finding keeps spawning new findings in the same area (a review spiral), pause before the next patch and step back to check whether an underlying design assumption is wrong instead of fighting finding by finding. Send the round-one brief again with the ledger (fixed, disputed, declined, with evidence), the same base diff, and the change since the last round. Ask the reviewer to check only open ids and changed code, and to mark each old id resolved or still open with a reason.

Stop. Agreement is APPROVE on the current behavior diff, with no open blocker or should and no concern of your own. When an item stays disputed after two replies, or the budget ends, write both sides in two or three lines each. Under full-send or kickoff, settle it yourself when the evidence is clear, and ask the user only when the answer changes the product. The end of the budget is not approval. When the loop ends, capture lessons from the ledger with the review-lessons skill.

Do not push during the loop. When you file or update the PR in a project where your global instructions allow model names, add this line to the description with the true verdict: `Reviewed with review-loop: <N> rounds with <model>. Verdict: <approved | not approved, see below>`. Report the rounds, the model, what review changed, the diff size before and after, the fixed and declined findings with reasons, and whether you pushed. In T3 Code, show this report with the report-page skill, with the ledger as one card per finding id.
