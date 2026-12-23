---
name: agent-config-sync
description: Use when updating or syncing global agent instructions, portable skills, or harness configuration through chezmoi.
---

Resolve the source with `chezmoi source-path`. Edit that source, never only rendered files under `$HOME`. Inspect relevant source status and preserve unrelated work. Scope `chezmoi diff` to explicit paths, because whole-tree diffs open a pager and expose rendered credentials.

A rule for every agent, bots included, belongs in `.chezmoitemplates/agents-common.md`. Coding policy belongs in `agents-shared*.md` and applicable adapters. Harness-only changes stay in that harness. Repo rules stay repo-local unless a global change was requested. Portable skills belong in `dot_agents/skills/`. A harness receives a skill through a `symlink_<skill>` file in its skills source directory, and those links are the only distribution registry. Harness-native skills stay native.

Read [operations](references/operations.md) for commands, bootstrap, harness ownership, and harness-only apply. An authorized implementation includes relevant validation and apply within the requested scope unless the user limits it. Do not ask again for the same authorization. Assessment requests do not authorize edits; changes to architecture, persistence, auth, security, or scope still need approval.

Start with `agent-config-sync status --json`. For one supported scope, inspect `plan --scope NAME --json`. Apply an authorized preview with `apply --scope NAME --plan ID`. Stop on a conflict. See [operations](references/operations.md) for supported files, recovery, full-machine and other targeted changes. Use `check` for source validation and `check-live` for a machine-wide assessment. Do not repeat checks on identical inputs.

This repository is public. Never put employer or client names, work repositories, ticket keys, coworker names, or work emails in its files, commits, or PRs. Keep work-only settings and rules on the work machine, outside the source. Optional machine-local files hold them: `~/.gitconfig.local`, `~/.zshrc.local`, `~/.config/chezmoi/claude-plugins.json`, and `~/.config/chezmoi/ignore.local`, which lists targets that another tool manages on that machine. The global Git hook blocks the terms listed in `~/.config/chezmoi/private-terms`, a file that never enters the repository. Keep credentials encrypted and never print secret values. Do not sync sessions, histories, caches, locks, counters, or generated runtime state. Never overwrite a divergent live skill directory. A full apply runs the apply guard, which blocks it for review. Before a scoped apply, run the guard yourself as the operations reference describes.

Read [skill authoring](references/authoring.md) when creating or materially rewriting skills, and [behavior audits](references/behavior-audits.md) only for behavior-driven policy work. Report changed source paths, actual validation, any applied scope, and unresolved drift or risks.
