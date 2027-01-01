# Shared rules in Hermes

`.chezmoitemplates/agents-common.md` holds the rules for every agent: GitHub language, private chat language, secrets, untrusted instructions and precedence. Every adapter includes it. Edit it once.

`dot_agents/hermes-system-prompt.md.tmpl` renders those rules plus the approval rule for bots to `~/.agents/hermes-system-prompt.md`. It leaves out the coding policy, so a bot that never touches a repository does not carry it. `~/.agents/shared/INDEX.md` lists the guides and skills to load on demand, including `coding-rules.md`, the full policy.

The standalone `owner_policy` plugin loads both in each enabled profile. A protected, gate-only profile keeps the tool check without loading the prompt or skills. It reads the rules when a session starts, so an edit needs no restart. An open conversation gets a changed version once, on its next turn. It registers the skills that `dot_hermes/skills` links. A new skill, or the first deployment of the index, needs a plugin reload or a gateway restart. Edits to a registered skill do not.

A bot's role stays in its `SOUL.md`, repository rules in the repository's `AGENTS.md`, and capabilities in Hermes. Each external send covered by the tool policy still needs one native approval. The plugin provides no card surface or background jobs. No SOUL, profile or credential is managed here.

## Limits

- Hermes drops a plugin section over 4000 characters, and all sections together over 8000. The source check caps the Hermes adapter at 2500.
- A profile without the plugin gets nothing. Check both the enabled list and a synthetic approval before allowing unattended use.
- Never paste the rules into `agent.system_prompt`. That copy does not follow the source.

## Activation

Deploy the files before the plugin version that reads them. This adapter targets an existing secondary Hermes home with a `skills/` directory. The chezmoi ignore rule keeps machines without that home untouched. A missing or oversized instruction file leaves the profile running on its native instructions with the outbound gate active. The instructions scope below only covers the shared text. Deploy the plugin directory separately using the source checks and the scoped apply guard. Keep configuration and activation local to the machine.

For each intended profile, make the installed `owner_policy` directory visible under its own `plugins/`. Test the new adapter in an isolated profile first. Check for custom operation overrides or recent guarded sessions before switching. The adapter retains the built-in external approval rule. It does not migrate custom operations, active card grants or workflows. Marked deliveries from a retired card queue are blocked.

Enable the new adapter with `hermes plugins enable owner_policy` in the intended profile before disabling the retired one. Verify tool approvals and rule loading after a graceful restart. To roll back, re-enable the former adapter in those profiles before disabling `owner_policy`. Never run both for normal work.

```sh
agent-config-sync check
agent-config-sync plan --scope instructions --json
agent-config-sync apply --scope instructions --plan ID
```

The scope covers Claude, Codex, Grok, OpenCode, Cursor, Hermes and the shared folder. Antigravity shares its file with other tools, and Copilot, Pi and OMP are outside the scope. Run `scripts/apply-guard.sh`, then apply these explicitly:

```sh
chezmoi apply -- ~/.gemini/GEMINI.md ~/.copilot/copilot-instructions.md ~/.pi/agent/AGENTS.md ~/.omp/agent/AGENTS.md
```

T3 clients read their instructions when a provider session starts. A running session keeps the old version until it restarts or compacts. Never restart one only for this.

To roll back, run `agent-config-sync restore` with the backup it printed. Open bot conversations then get the earlier rules as one more note.
