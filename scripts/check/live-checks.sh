check_live_pi_enabled_models() {
  local settings="$HOME/.pi/agent/settings.json"
  if jq -e '(.enabledModels | all(. != "openai-codex/gpt-5.6-luna"))
    and (.enabledModels | any(. == "openai-codex/gpt-6.1-sol"))
    and (.enabledModels | any(. == "xai/grok-4.7"))
    and (.enabledModels | all(. != "xai/grok-4.5" and . != "xai/grok-4.6"))' "$settings" >/dev/null 2>&1; then
    pass 'live Pi enabled models include Sol and Grok 4.7 and exclude Luna, Grok 4.5 and Grok 4.6'
  else
    err 'live Pi enabled models must include Sol and Grok 4.7 and exclude Luna, Grok 4.5 and Grok 4.6'
  fi
}

mcp_ignored() {
  ignored_target "${1#"$HOME"/}" "$live_ignored"
}

check_live_opencode_config() {
  local config="$HOME/.config/opencode/opencode.jsonc"
  if mcp_ignored "$config"; then
    pass "live OpenCode config ignored locally"
  elif [[ ! -e "$config" && ! -L "$config" ]]; then
    pass "live OpenCode config not yet applied: $config"
  elif [[ -L "$config" || ! -f "$config" ]]; then
    err "live OpenCode config must be a managed regular file: $config"
  elif chezmoi "${SRC[@]}" verify "$config" >/dev/null 2>&1; then
    pass 'live OpenCode config matches canonical source'
  else
    err 'live OpenCode config differs from canonical source'
  fi
}

if [[ "$MODE" == live ]]; then
  echo "== agent-config-sync live checks (read-only) =="
  live_ignored="$(chezmoi "${SRC[@]}" ignored)"
  GROK_CONFIG_LIVE="${HOME}/.grok/config.toml"
  OMP_CONFIG_LIVE="${HOME}/.omp/agent/config.yml"
  OMP_MCP_LIVE="${HOME}/.omp/agent/mcp.json"

  if ! active_harness grok && ! command -v grok >/dev/null; then
    echo 'SKIP inactive Grok configuration'
  elif mcp_ignored "$GROK_CONFIG_LIVE"; then
    pass "live config ignored locally: $GROK_CONFIG_LIVE"
  elif [[ ! -e "$GROK_CONFIG_LIVE" ]]; then
    err "live Grok config missing: $GROK_CONFIG_LIVE"
  elif grep -Fxq 'default = "grok-4.7"' "$GROK_CONFIG_LIVE" \
    && ! grep -Eq 'grok-4\.[56]' "$GROK_CONFIG_LIVE"; then
    pass 'live Grok config defaults to Grok 4.7'
  else
    err 'live Grok config default or effort is stale'
  fi

  if ! active_harness omp; then
    echo 'SKIP inactive OMP profile'
  elif [[ ! -e "$OMP_CONFIG_LIVE" ]]; then
    pass "live OMP config not yet applied: $OMP_CONFIG_LIVE"
  elif [[ -L "$OMP_CONFIG_LIVE" ]]; then
    err "live OMP config must be a managed regular file: $OMP_CONFIG_LIVE"
  elif cmp -s "$OMP_CONFIG_LIVE" "$ROOT/dot_omp/agent/config.yml"; then
    pass 'live OMP config matches canonical source'
  elif ! grep -q '^providers:' "$OMP_CONFIG_LIVE" || ! grep -q '^modelRoles:' "$OMP_CONFIG_LIVE"; then
    err 'live OMP config is not a recognized managed file'
  else
    err 'live OMP config differs from canonical source'
  fi

  if ! active_harness omp; then
    echo 'SKIP inactive OMP connectors'
  elif mcp_ignored "$OMP_MCP_LIVE"; then
    pass "live config ignored locally: $OMP_MCP_LIVE"
  elif [[ ! -e "$OMP_MCP_LIVE" ]]; then
    pass "live OMP MCP config not yet applied: $OMP_MCP_LIVE"
  elif [[ -L "$OMP_MCP_LIVE" ]]; then
    err "live OMP MCP config must be a managed regular file: $OMP_MCP_LIVE"
  elif ! jq -e . "$OMP_MCP_LIVE" >/dev/null 2>&1; then
    err 'live OMP MCP config is not valid JSON'
  elif cmp -s "$OMP_MCP_LIVE" "$OMP_MCP"; then
    pass 'live OMP MCP config matches canonical source'
  else
    err 'live OMP MCP config differs from canonical source'
  fi
  check_live_primary_global_targets
  check_live_agent_hook_policy

  check_mcp_registry_and_config

  if [[ -f "$MANIFEST" ]]; then
    check_live_portable_links
  else
    err "manifest missing for live portable checks: $MANIFEST"
  fi

  if active_harness pi; then
    check_live_pi_enabled_models
  else
    echo 'SKIP inactive Pi model choices'
  fi
  check_live_opencode_config

  echo
  [[ "$fail" -eq 0 ]] && { echo "PASSED: live checks"; exit 0; }
  echo "FAILED: live checks"; exit 1
fi
