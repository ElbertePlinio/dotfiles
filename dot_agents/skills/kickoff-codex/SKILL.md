---
name: kickoff-codex
description: Use only when the user explicitly requests the kickoff-codex workflow by name, including $kickoff-codex or /kickoff-codex.
---

Run [kickoff](../kickoff/SKILL.md) with the original request and its authorization limits. Keep the same issue, QA, review, merge and installation gates. A mention alone grants no permission. Use [review-lessons](../review-lessons/SKILL.md) before editing. Share the routed lessons with workers and reviewers.

Delegation. Follow the shared provider routes. Use native Codex children when they support the selected settings. In T3 use delegate_task for cross-provider work or unsupported native options. Outside T3 use the provider's native harness, CLI or protocol. Reviews are read-only. Tests need shell access in a permitted workspace. Retain task IDs and collect settled results before proceeding. T3 children inherit the calling thread's workspace. Bind the current thread to the task worktree through t3_worktree_handoff before delegating there. Do not create top-level threads as a substitute for child tasks. If required models or worktree binding are unavailable, report the specific blocker rather than silently substituting. Do not use Claude-only Workflow, agent(), SendMessage, or codex-run tools from Codex.

On a waiting PR, confirm the watch. Keep the original delivery open until its evidence and dependencies are complete. Only the owner thread asks for decisions.
