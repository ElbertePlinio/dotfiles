---
name: babysit-pr
description: Use when the user asks to watch, monitor, or babysit a PR, or when full-send, full-stop, kickoff, or takeover reaches its babysitting step.
metadata:
  origin: Idea from t3dotgg/tstack babysit-pr (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

For version PRs managed by devloop-release, leave the merge to the owner. Never rebase, push to or auto-merge their release branches. Report any blockers.

For authorized owner merges use the [selected route](../kickoff/references/merge-window.md). If the queue owns the candidate, observe it without a second merger. On the window route hold the turn through required CI with M ci T PR. Release for edits or other waits. Verify M check T PR immediately before merging and confirm integration. Record `M merged T PR FULL_MERGE_SHA` on confirmation. A watch alone grants no merge permission.

Waiting. Never write your own polling or sleep loop, and run one watcher per PR. Compact a long thread before calling `watch_pull_request` so an expired prompt cache does not rewrite a huge context on every wake. In T3 Code, handle the current checks and comments first, then call `watch_pull_request` and end your turn. T3 wakes you when a check fails, the required checks pass, someone comments or reviews, or the branch conflicts. Only the thread that owns the PR watches it; a delegated child never does. A wake is news, not a merge decision. Call `unwatch_pull_request` before you hand off or ask the user a question, and call `watch_pull_request` again after the answer. If T3 says it stopped watching, check `gh api rate_limit --jq .resources.graphql`, and when it is near zero, wait for the reset with one background command. Outside T3, run `gh pr checks <n> --watch --required` in the background so its exit wakes you, then read the reviews and comments. If a gating bot has not reviewed the head yet, wait once with one background `sleep 600` and read again. If it still has not, report it as the blocker. Start the watch again after each push. When an event needs no action, end your turn without a message.

Checks. Follow the global CI rules in ~/.agents/shared/coding-rules.md, including for Actions billing or usage limits. Leave unavailable workers to scheduled retries. For a confirmed infrastructure flake without a scheduled retry, rerun only the affected job once after recovery if authorized. Treat test failures as blockers. Never merge with failed or pending checks. When GraphQL is used up, read the PR through REST with `gh api repos/<owner>/<repo>/pulls/<n>` and checks with `.../commits/<sha>/check-runs`.

Reviews. Assess every unresolved thread and every comment since the latest push against the current source, and skip what you already answered. Check every bot finding against the source before you change code. Fix confirmed defects within scope. If the repo has `.macroscope/check-run-agents/*.md`, read those rules before you answer Macroscope. Greptile and Macroscope gate the merge when the repo uses them. CodeRabbit is advisory, so never wait for it or hold a merge for it. Keep the PR at the size the goal needs. Decline unnecessary tests, guards and compatibility work. Use [triagem](../triagem/SKILL.md) before proposing any follow-up. Prefer the fix that deletes or narrows code.

Replies. Answer review bots on the PR and resolve their threads after the reply posts. Replies to people stay drafts in your report for the user to send. Start every reply with this note, in the user's repos and in other projects. Use the short name of the verified model, such as Opus 5.6, or, without one, the harness name:

```md
> [!NOTE]
> 🤖 <model> responding on behalf of Elberte

Reply text starts here.
```

Lead with the conclusion, cite the code, check, or reproduction, and keep it short. Check the reply for secrets and private details before you post it.

Base branch. Keep the branch current. `watch_pull_request` reports conflicts only, so check `gh pr view <n> --json mergeStateStatus` for BEHIND before you call the PR ready. Right before a merge, fetch and check the PR again. Never merge when it is BEHIND or DIRTY, or when base commits after the last green run touch this PR's files: rebase, push, and wait for green again. If an overlapping PR makes this one obsolete, stop and ask before you close anything. Merge only with the user’s explicit confirmation for this PR in this conversation. Otherwise report that it is ready. After the merge, capture lessons from the PR's human and bot reviews with the review-lessons skill.
