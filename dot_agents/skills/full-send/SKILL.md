---
name: full-send
description: Use when the user says "full send". They are not watching and want the work taken to a merged PR.
metadata:
  origin: Idea from t3dotgg/tstack full-send (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

The user said "full send" because they are not watching this thread. They read your messages long after you stop. You own the work from its current state to a merged PR. Without a clear full-send request, do not assume this autonomy.

Grant. Only the user’s explicit confirmation for this PR in this conversation authorizes a merge, auto-merge or entry into a merge queue. Full-send lets you force-push this task's own branch with `--force-with-lease` after a rebase. It also lets you use any test method that proof needs without asking first, such as browser automation, simulators, running the app, or screenshots. That replaces ask-first test rules in project files for this task. Rules about how to test still apply, and a harness approval prompt still applies.

Use [the delivery contract](../kickoff/references/delivery.md) at intake, on every wake and before handback. Follow [Brontes recovery](../kickoff/references/brontes.md) for a suspected lab failure.

Delivery route. For an authorized owner merge, choose once using [merge window](../kickoff/references/merge-window.md). When the configured queue is active and ready, follow [admission](../review-loop/references/admission.md) instead of steps 4–6. Track actual integration and green checks before reporting. Never submit under full-stop. Otherwise reserve the window after independent review, before full validation. Hold through required CI on the pinned head. Release on failure, other waits or verified merge.

Steps.

1. Finish the change with the smallest change that works. Fix the case that happened, not every case that could. On the default branch, branch first in `~/Projects/.worktrees/<repo>/<branch>`. Load the repo's lessons with the review-lessons recall step before you edit.
2. Prove it, as the proof paragraph describes.
3. Use [review-loop](../review-loop/SKILL.md) to select the independent review or council. Run repository checks and PickCheck before publication. Never resume a worker idle for more than 5 minutes; start a fresh worker with the diff and findings instead.
4. File the PR with the file-pr skill, on the checked head. Update against the target before final checks. Never rebase between validation and filing.
5. Compact a long thread before watching, then babysit it with the babysit-pr skill. Fix real findings and CI failures. Prove each fix and recheck affected behavior within the tier's cumulative review round budget in [review-loop](../review-loop/SKILL.md) before you push.
6. Merge only after the gate passes and the user has confirmed this PR in this conversation.
7. Report the PR link, the merge commit, your proof, the review verdict, and each decision you made for the user. Use the native format. For changes under review, include [measured impact](../kickoff/references/impact.md) or state what remains unmeasured.

Stay active from step 1 to step 7. If you end your turn while checks or bots are pending, nothing wakes you, unless a watcher from babysit-pr runs. If you stop before the merge, unwatch first.

Proof. Reproduce the failure and see the same case pass, or demonstrate the new acceptance criteria. Run the checks the repository CI runs. Respect the permanent test budget. Check the affected surfaces below, combining them when needed. Green mocks alone cannot prove a user journey. A tier alone never requires an unrelated device, storage or backend test. Document inapplicable checks and missing evidence.

- Presentation or interaction: preview real fonts and states. Exercise changed focus, gestures and reduced motion. Use one focused isolated Brontes smoke for OS, pointer or window dependencies via [computer-use](../computer-use/SKILL.md). Use [device-pass](../device-pass/SKILL.md) for changed multi-step or sensitive UI journeys. Never use the personal browser or a parallel browser.
- Backend or CLI: test observable behavior and failure handling. Verify consumers and compatibility for public contracts, denied access for auth, retries and competing writes for concurrency. For Stripe use test mode or a sandbox and drive webhooks with the Stripe CLI.
- Data or deployment: test migrations on staging or a disposable copy and prove recovery. Document rollback for risky changes. Test the affected release or feature flag boundary before rollout.

Merge gate. Require evidence covering the final diff, PickCheck and all required checks green on the latest revision, including flaky checks. Never merge with pending or failing checks. Follow the review-loop coverage requirement. Record any disagreement settled with evidence separately from approval. A dispute cannot waive mandatory coverage or an owner gate. Wait for gating bots and address their findings. Advisory bots do not gate. No person may still request changes. Require an up-to-date mergeable branch. Merge with the repository’s usual method. Never use admin bypass. Confirm actual integration, including for queues and auto-merge. Record [review outcomes](../review-loop/references/measurement.md) once after merge.

Data continuity. When storage, schema, sync, identity, package ID or signing affects a local profile, test stable → nightly → stable on disposable data. Write with each version and read with the other after restart. Verify offline edits, account separation and compatibility. Keep the same Android package and signer, desktop profile and web origin or authenticated sync. Keep test services separate. Combine only compatible records from the same account after a verified backup. Never copy credentials or clear storage. Preserve both copies and ask on conflict. Report unverified paths.

Nightly. After a verified merge in a personal or Pickforge app, run `devloop merged <full-merge-sha>` from its main checkout when available. Check `devloop status` for every matching target. Confirm the installed SHA. Report pinned, waiting or failed targets separately. A squash merge can leave a preview pinned. Verify equivalent changes before unpinning it. Check the build and profile before adding a recipe. Never publish, change the release version or merge another branch for this step.

Stable releases. Check `devloop-release status` when available. The local timer maintains one version PR per distributable app after its nightly installs. Only the owner may merge a release PR. Never auto-merge it. The timer tags a verified owner merge only for reviewed draft workflows with signing configured. Report missing CI or signing. Keep publication manual. For new apps, check the release profile alongside the nightly recipe.

Asking. Use persistent native input for consequential choices and genuine blockers. Include the PR, evidence, options and recommendation. Follow the delivery contract for waits and fallback. Keep hard stops and owner-only actions intact. Never infer authorization from silence.
