#!/bin/sh
set -eu

# Stop auto-registering Sentry MCP globally (0 Claude calls in 7d); keep ~/.local/bin/sentry-mcp for on-demand use.
if ! command -v claude >/dev/null 2>&1; then
  exit 0
fi

if claude mcp get sentry 2>/dev/null | grep -q 'Scope: User config'; then
  claude mcp remove --scope user sentry >/dev/null
fi
