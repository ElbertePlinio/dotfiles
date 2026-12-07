#!/bin/sh
set -eu

# Register the Bitwarden MCP for Claude Code only. It reads and adds items as the agents
# account, which sees only the Agents collection. Bots and the pc-hub never get it.
wrapper="$HOME/.local/bin/bitwarden-mcp"
if command -v claude >/dev/null 2>&1 && ! claude mcp get bitwarden >/dev/null 2>&1; then
  claude mcp add --scope user bitwarden -- "$wrapper" >/dev/null
fi
