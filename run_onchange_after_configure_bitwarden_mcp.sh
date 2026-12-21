#!/bin/sh
set -eu

# Stop auto-registering Bitwarden MCP globally (0 Claude calls in 7d); keep ~/.local/bin/bitwarden-mcp for on-demand use.
if command -v claude >/dev/null 2>&1 && claude mcp get bitwarden 2>/dev/null | grep -q 'Scope: User config'; then
  claude mcp remove --scope user bitwarden >/dev/null
fi
