# Shared agent services

The four shared capabilities are project memory, the preferences vault, code search and library documentation.
Edit [the registry](../dot_agents/mcp-targets.json) in the chezmoi source. Use Python 3.11 or later for TOML checks.
Keep shared definitions public. Only Pi renders existing private headers from the age bundle.
Never copy another profile's credentials, tool approvals, sessions or history.

| Client | Owner and format | Exceptions |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | Local user TOML, `mcp_servers` | The vault uses an underscore. Preserve local headers. |
| [Claude Code](https://code.claude.com/docs/en/mcp) | Native `mcp add-json --scope user` in `~/.claude.json` | Context7 uses its plugin. Settings alone cannot register user servers. |
| Grok | Generated TOML, owned only by chezmoi | Preserve local privacy settings. Check imports with `grok mcp list --json`. |
| Pi | Private generated JSON | The extension already exposes project memory. |
| OMP | Generated JSON | Use the public Context7 endpoint even without Codex. Suppress duplicate aliases. |
| [Antigravity](https://antigravity.google/docs/cli/mcp/) | Native `agy mcp add` | HTTP uses `serverUrl`. |
| [Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers) | Private generated JSON | Only list read tools. |
| Cursor | Local user JSON | Keep workspace arguments for CodeGraph. |
| [OpenCode](https://opencode.ai/docs/mcp-servers) | Generated strict JSON | Use remote URLs and local command arrays. |
| [VS Code](https://code.visualstudio.com/docs/agent-customization/mcp-servers) | Generated Linux user JSON | Use `servers` and `inputs`. |

T3 uses the active provider's tools. Check the session before adding any T3 server.
Manage T3 overrides with its own MCP tools. A blank global list does not mean the session lacks tools.
The registry does not grant access to any paid service. Existing client-specific integrations stay in their adapters.

## Installation and recovery

1. Initialize each intended default profile. Close clients that write their configuration. Keep a private local backup.
2. Run `agent-config-sync check` and `agent-config-sync parity`. Check for local edits before a guarded apply.
3. Run `agent-config-sync connect` for existing local profiles. Cursor and Antigravity can initialize an MCP file in an existing profile directory. Other missing files are skipped. Grok stays under chezmoi.
4. Run `agent-config-sync apply` for managed targets, then repeat `parity`. Restart the clients. Confirm availability with their MCP listings.

Connect refuses conflicting commands, disabled entries, malformed files, symlinked profiles and redirected account homes it detects.
It checks all profiles before writing. A native command failure can leave earlier additions in place.
Correct the local conflict and rerun. Running connect again leaves matching services alone.
Codex adds TOML tables without starting OAuth. Cursor merges JSON. Both validate the result before replacing the file.
Claude and Antigravity write through their own CLIs. Never force a scoped apply over local settings.

Parity checks declarations. An extension checks its local adapter.
A plugin checks its enabled setting. None of these proves a successful tool call.
A question mark means unverified. An absent client file has no local declarations.
A partial local profile fails the live check, including the one after apply or sync.
Managed files may already be installed. Run connect and recheck with `agent-config-sync check-live`.

For rollback, revert the source change and reapply only verified managed targets.
Remove only registrations added in this run using the client's user scope. Compare with the private backup first.
Restore a whole file only when you can prove it has no newer local changes.

## Memory in coding sessions

New Claude Code and Codex sessions start with their instructions and current request.
Their managed hooks no longer send lifecycle events to ai-memory or load a previous session.
This also stops automatic cross-client handoffs and post-compaction recaps from those hooks.
Let older sessions finish and check that their queued events have been delivered.
An interrupted client can leave records in the local hook queue that search cannot see yet.
Other clients can still capture events and import local history for an empty project.

Keep explicit project queries available. For `memory_query`, supply a single verified
workspace and project pair in `scopes`. Passing the pair directly can include personal
profile matches. Use the direct pair for other project operations, including writes.
Resume by task or session ID and confirm a past decision against the current request,
code or test. Existing history stays on disk.

The Claude settings template sets `autoMemoryEnabled` to `false`. For a locally owned
settings file, set that key in the active user profile. Keep any managed settings intact.
Codex owns its own `~/.codex/config.toml`. Merge these keys into the existing tables of each
intended profile without replacing other settings or copying the file into this repository.

```toml
[features]
memories = false

[memories]
use_memories = false
generate_memories = false
```

Check `codex features list` and the effective user settings in a new session.
Profile, project or organization overrides can change the effective result.
To undo the change, restore just the previous values, including absent keys, and the prior
hook templates. Review the scoped diff and apply guard before restoring any managed target.

## Shared behavior

Codex supports [hooks](https://developers.openai.com/codex/hooks/) and [plugins](https://developers.openai.com/plugins/build/plugins).
Grok 1.0.112 documents TOML, plugin discovery and hook compatibility in its bundled user guide,
chapters 07, 09 and 10. Verify the installed format with `grok mcp add --help` and `grok inspect --json`.
Inspect locally. Raw output can contain private data.

Use shared model and effort guidance. Query the live catalog instead of copying a model table.
Keep automatic delegation and complexity hooks retired. Keep workflow checks and the other clients’ capture settings intact.
Use the same Context7 lookup procedure across adapters. Keep native reviewer definitions where the client supports them.
Portable skills supply the common roles and commands. Do not mirror every native subagent or add parallel slash commands.

Hermes has no managed MCP profile. The standalone `owner_policy` plugin loads shared rules and linked skills in participating profiles. See [Shared rules in Hermes](../scripts/hermes-policy-activation.md).
Cursor loads `~/.cursor/rules/shared.mdc`. Grok and OMP read that file too, so it holds the common rules and points to the full policy.
The retired SOUL template and private skills tree are absent. Legacy bridge exclusions protect local runtime state.
Do not delete live Hermes content or remove the guarded retirement list.
