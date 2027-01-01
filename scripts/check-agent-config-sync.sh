#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
SRC=(--source "$ROOT")
fail=0
MODE=default
for arg in "$@"; do
  case "$arg" in
    --check-live-migration) MODE=live ;;
  esac
done
required=(chezmoi python3 jq)
if [[ "$MODE" == default ]]; then
  export AGENT_CONFIG_SYNC_SOURCE_CHECK=1
  required+=(git bun rg zsh)
else
  command -v jq >/dev/null || { echo "agent-config-sync: live checks require jq on PATH" >&2; exit 1; }
  profile="$HOME/.config/agent-config-sync/doctor.json"
  [[ -e "$profile" ]] || profile="$ROOT/dot_config/agent-config-sync/doctor.json"
  jq -e '.version == 1 and (.harnesses | type == "array" and all(.[]; type == "string"))' "$profile" >/dev/null || {
    echo 'agent-config-sync: invalid harness profile' >&2
    exit 1
  }
  active_harness() { jq -e --arg client "$1" '.harnesses | index($client) != null' "$profile" >/dev/null; }
  if active_harness grok; then required+=(grok); fi
fi
for tool in "${required[@]}"; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf 'agent-config-sync: %s checks require %s on PATH\n' "$MODE" "$tool" >&2
    exit 1
  fi
done

if ! python3 -c 'import tomllib' 2>/dev/null; then
  echo "agent-config-sync: MCP checks require Python 3.11 or later" >&2
  exit 1
fi

python3 "$ROOT/scripts/check-hermes-policy.py"
python3 -IB "$ROOT/scripts/test-hermes-owner-policy.py"
python3 -IB "$ROOT/scripts/test-panteao-jogo.py"

CHECK_MODULE_DIR="$ROOT/scripts/check"
for module in \
  lib.sh \
  agent-hook-policy-checks.sh \
  lanes-mcp-checks.sh \
  retirement-checks.sh \
  sync-flow-fixture.sh \
  source-checks.sh \
  mcp-live-checks.sh \
  live-checks.sh \
  rendered-checks.sh \
  ai-memory-capture-checks.sh \
  source-policy-checks.sh \
  encryption-policy-checks.sh \
  hermetic-target-checks.sh; do
  # shellcheck source=/dev/null
  source "$CHECK_MODULE_DIR/$module"
done
