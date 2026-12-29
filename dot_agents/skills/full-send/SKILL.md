---
name: full-send
description: Use when the user says "full send". They are not watching and want the work taken to a merged PR.
metadata:
  origin: Idea from t3dotgg/tstack full-send (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

The user said "full send" because they are not watching this thread. They read your messages long after you stop. You own the work from its current state to a merged PR. Without a clear full-send request, do not assume this autonomy.

Grant. A full-send request lets you merge the PR when the merge gate passes, and force-push this task's own branch with `--force-with-lease` after a rebase. It also lets you use any test method that proof needs without asking first, such as browser automation, simulators, running the app, or screenshots. That replaces ask-first test rules in project files for this task. Rules about how to test still apply, and a harness approval prompt still applies.

Use [the delivery contract](../kickoff/references/delivery.md) at intake, on every wake and before handback. Follow [Brontes recovery](../kickoff/references/brontes.md) for a suspected lab failure.

For owner projects enrolled in `~/.config/devloop/land.json`, hand off reviewed changes to `devloop-land submit` instead of babysitting CI under a lock. Otherwise follow the [merge window](../kickoff/references/merge-window.md). Keep focused proof and review parallel. Reserve and update the target before final checks in step 3. Keep the window through required CI. Recheck before step 6. Release on failure, other waits or verified merge.

Steps.

1. Finish the change with the smallest change that works. Fix the case that happened, not every case that could. On the default branch, branch first in `~/Projects/.worktrees/<repo>/<branch>`. Load the repo's lessons with the review-lessons recall step before you edit.
2. Prove it, as the proof paragraph describes.
3. Use [review-loop](../review-loop/SKILL.md) to select the independent review or council. Run repository checks and PickCheck before publication. Never resume a worker idle for more than 5 minutes; start a fresh worker with the diff and findings instead.
4. File the PR with the file-pr skill, on the checked head. Update against the target before final checks. Never rebase between validation and filing.
5. Compact a long thread before watching, then babysit it with the babysit-pr skill. Fix real findings and CI failures. Prove each fix and recheck affected behavior within the tier's cumulative review round budget in [review-loop](../review-loop/SKILL.md) before you push.
6. Merge when the merge gate passes.
7. Report the PR link, the merge commit, your proof, the review verdict, and each decision you made for the user. Use the native format. For changes under review, include [measured impact](../kickoff/references/impact.md) or state what remains unmeasured.

Stay active from step 1 to step 7. If you end your turn while checks or bots are pending, nothing wakes you, unless a watcher from babysit-pr runs. If you stop before the merge, unwatch first.

Proof. Proof is evidence you saw yourself in this session, such as command output, a reproduction, or a screenshot. Reproduce the original failure, apply the fix, and watch the same reproduction pass. Run the checks the repo's CI runs. Commit a permanent test only when it clears the keep bar in your global instructions (and stays within `.pickcheck.json` when present). Match UI and runtime proof depth to the tier in [review-loop](../review-loop/SKILL.md): component preview with real fonts for T0 widget changes, one focused isolated Brontes lab smoke (`brontes-use --mode lab`, per [computer-use](../computer-use/SKILL.md)) for OS-dependent T1, and full [device-pass](../device-pass/SKILL.md) for T2 or changed journeys. Never run a parallel Agent Browser or fall back to the user's personal browser. Green mocked tests do not prove the user experience. For a migration, run it against staging or a copy of the data, keep it compatible with the running code, and prove the rollback or a verified backup. For Stripe, use test mode or a sandbox, and drive webhooks with the Stripe CLI. Write the rollback path in the PR. Recover missing proof before escalating an owner-only blocker.

Merge gate. Merge only when all of these hold on the latest commit. Your proof covers every change in the diff. Every required check is green, with none pending or failing, including flaky ones. PickCheck passes. The reviewers approved the latest behavior diff, or each open dispute is settled with evidence and written in the PR. Gating review bots have finished, and each finding is fixed or answered with a reason; advisory bots such as CodeRabbit do not gate. No person still requests changes. The branch is up to date with the default branch, and GitHub reports it mergeable. Merge with the repo's usual method and never with `--admin` or another bypass. With a merge queue or auto-merge, stay until GitHub reports the PR merged.

Data continuity. Required for T2 changes and any personal app or web change that touches storage, schema, sync, package ID, or signer; skip for pure UI, copy, layout, or keybinding changes. Test stable → nightly → stable with a disposable profile. Write on each version and read on the other after restart. Check offline edits, account boundaries and schema compatibility. Use one Android package and signer per personal install, one desktop profile, and a consistent web origin or authenticated sync. Keep test services separate. Combine compatible records only within the same account after a verified backup. Never copy credentials or clear storage. Preserve both copies and ask on conflict. Report any unverified path.

Nightly. After a verified merge in a personal or Pickforge app, run `devloop merged <full-merge-sha>` from its main checkout when available. Check `devloop status` for every matching target. Confirm the installed SHA. Report pinned, waiting or failed targets separately. A squash merge can leave a preview pinned. Verify equivalent changes before unpinning it. Check the build and profile before adding a recipe. Never publish, change the release version or merge another branch for this step.

Stable releases. Check `devloop-release status` when available. The local timer maintains one version PR per distributable app after its nightly installs. Only the owner may merge a release PR. Never auto-merge it. The timer tags a verified owner merge only for reviewed draft workflows with signing configured. Report missing CI or signing. Keep publication manual. For new apps, check the release profile alongside the nightly recipe.

Asking. A question in a normal message goes unseen, and the thread looks done. Use the question tool, `AskUserQuestion` in Claude Code, so the thread shows it waits. Put all the context in the question: the PR link, what blocks you, and the options with your recommendation first. Ask only when you cannot continue alone: you cannot prove the change, the gate cannot pass and you cannot fix it, the goal is ambiguous in a way that changes the result, another PR makes this one obsolete, or the next step is one of the hard stops in your global instructions, such as real money or production data without a backup. Decide everything else with sensible defaults, and list those decisions in the report. Leave the PR open while waiting. Use the delivery contract fallback only when native input is unsupported.
