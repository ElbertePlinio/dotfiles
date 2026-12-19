---
name: codex
description: Use to run an OpenAI model through Codex from Claude Code outside T3, including the OpenAI council seat, or to run computer use in the Codex desktop app.
---

Outside T3 run Codex tasks through `~/.claude/skills/codex/scripts/codex-run` with the brief on stdin and `run_in_background`. Follow the shared effort policy. The default is Astra. Use `--model sol` only on explicit request for GPT-6.1 Sol. Never substitute GPT-6.2 Sol.

`codex-run author --repo <worktree> --model astra --effort <e>` edits a task worktree you own. Never use the main checkout. `codex-run review --repo <repo> --rev <sha>` and `codex-run investigate --repo <repo> --rev <sha>` run with full access in a fresh detached worktree under `~/Projects/.worktrees/<repo>/`, so the model can run tests, builds, network, and Xvfb, and the worktree is removed afterwards even on failure. The script tells the model to stay read-only and adds the standing prohibitions on dispatch, release, publish, tag, push, and sudo.

Write briefs the same way you would for any worker: requirements, owned files or the exact diff (`git diff origin/main...<sha>`), validation evidence, and scope limits. Leave out the author's rationale and other reviewers' findings from a review brief, and ask for findings with file, line, severity, and a concrete failure scenario with the inputs or state and the wrong result. A finding without one counts as a nit.

Output goes to `~/.pickforge/codex-runs/<repo>/<mode>-<sha>-<time>/` unless you pass `--out`. The script prints the session id, the exit status, and the path of `last-message.md`, which holds the result. `events.jsonl` and `stderr.log` hold the full run. A `stray-changes.txt` line means the model edited files during an assessment. The worktree is already gone, so report it and treat the run as suspect; nothing it changed is kept.

To send repairs or a recheck to the same Codex session, pass `--resume <session-id>` with the same mode and model, the new `--rev`, and a brief that lists only the findings and what changed. A resumed review runs in a fresh worktree at the new revision.

A nonzero exit or a `failed=` line is a run failure: read `stderr.log` and the error before retrying. Tell provider, auth, or quota errors apart from model defects, and do not switch models or raise effort because of them.

Browser and computer-use tasks fail in `codex exec`, because only the Codex desktop app grants that access. Run them with `~/.claude/skills/codex/scripts/codex-desktop-run <prompt-file>` (or `-` for stdin), in the background. It opens `codex://new?prompt=...` to prefill a new thread, presses Return through System Events, and prints the final answer from the session rollout in `~/.codex/sessions/`. The app takes focus while it sends the prompt, and computer use may take it again. The script brings back the app the user was in when the run ends, so the user knows the Mac is free; if you stop a run early, bring that app back yourself. The thread uses the model and access shown in the app composer. Write the prompt as a complete brief: read-only limits, exact URLs, exact output paths for any files, and which browser to use when the user's browsers hold different accounts. Exit 2 means the thread did not start, and the error names a screenshot of the screen. Exit 3 means it timed out, and the thread may still run in the app.
