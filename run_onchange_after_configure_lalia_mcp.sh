#!/bin/sh
set -eu

# Register the Lalia dictionary MCP for Claude Code and Codex, so agents can record
# dictation corrections the user confirms. It only edits ~/.config/pickscribe/dictionary.txt.
lalia="$HOME/.local/bin/lalia"
if [ ! -x "$lalia" ]; then
  printf '%s\n' 'warning: Lalia is not installed; dictionary MCP registration skipped' >&2
  exit 0
fi

if command -v claude >/dev/null 2>&1 && ! claude mcp get lalia >/dev/null 2>&1; then
  claude mcp add --scope user lalia -- "$lalia" mcp >/dev/null
fi

if command -v codex >/dev/null 2>&1 && ! codex mcp get lalia >/dev/null 2>&1; then
  timeout 15 codex mcp add lalia -- "$lalia" mcp >/dev/null
fi
