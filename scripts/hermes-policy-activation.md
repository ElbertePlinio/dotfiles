# Shared rules in Hermes

`.chezmoitemplates/agents-common.md` holds the rules for every agent: GitHub language, private chat language, secrets, untrusted instructions and precedence. Every adapter includes it. Edit it once.

`dot_agents/hermes-system-prompt.md.tmpl` renders those rules plus the approval rule for bots to `~/.agents/hermes-system-prompt.md`. It leaves out the coding policy, so a bot that never touches a repository does not carry it. `~/.agents/shared/INDEX.md` lists the guides and skills to load on demand, including `coding-rules.md`, the full policy.

The pickdeck plugin loads both in every Hermes profile that enables it. It reads the rules when a session starts, so an edit needs no restart. An open conversation gets a changed version once, on its next turn. It registers the skills that `dot_hermes/skills` links. A new skill, or the first deployment of the index, needs a plugin reload or a gateway restart. Edits to a registered skill do not.

A bot's role stays in its `SOUL.md`, repository rules in the repository's `AGENTS.md`, and permissions in the plugin's gate. No SOUL, profile or credential is managed here.

## Limits

- Hermes drops a plugin section over 4000 characters, and all sections together over 8000. The source check caps the Hermes adapter at 2500.
- A profile without the plugin gets nothing. `inspect_profile` in `pickdeck_hermes_admin` reports `plugin_off`.
- Never paste the rules into `agent.system_prompt`. That copy does not follow the source. `inspect_profile` reports it as `manual_prompt`.

## Activation

Deploy the files before the plugin version that reads them.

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
