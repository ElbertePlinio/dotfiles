# Complexity checks and delegation decisions are not automatic. pickcheck (formerly
# complexity-gate) stays a manual pre-publication check and the delegation gate is retired, so no
# managed harness may register either on edit, tool, or stop events. Unrelated
# hooks must survive the removal.
AGENT_HOOK_FORBIDDEN_PATTERN='pickcheck|complexity-gate|agent-delegation-gate|delegation-gate\.ts'

# Prints every hook command string in a rendered JSON hook document.
hook_commands() {
  jq -r '[.. | objects | .command? | strings] | .[]' "$1"
}

check_hook_document_policy() {
  local label="$1" rendered="$2"
  shift 2
  local commands required

  if ! commands="$(hook_commands "$rendered")"; then
    err "$label hooks are not valid JSON"
    return
  fi
  if grep -Eq "$AGENT_HOOK_FORBIDDEN_PATTERN" <<<"$commands"; then
    err "$label registers an automatic complexity or delegation hook"
  else
    pass "$label has no automatic complexity or delegation hook"
  fi
  for required in "$@"; do
    if grep -Fq -- "$required" <<<"$commands"; then
      pass "$label keeps unrelated hook: $required"
    else
      err "$label lost unrelated hook: $required"
    fi
  done
}

# Optional hook tools are pinned so the policy checks do not depend on this
# machine. Absent tools must drop only their own hooks.
AGENT_TOOLS_ON=(--override-data '{"agentTools":{"aiMemory":"/usr/bin/ai-memory","herdr":"/usr/bin/herdr"}}')
AGENT_TOOLS_OFF=(--override-data '{"agentTools":{"aiMemory":"","herdr":""}}')

check_absent_hook_tools() {
  local template rendered="$TMP/hook-tools-absent.json"
  for template in dot_claude/settings.json.tmpl dot_codex/hooks.json.tmpl \
    dot_cursor/hooks.json.tmpl dot_grok/hooks/ai-memory.json.tmpl; do
    if chezmoi "${SRC[@]}" execute-template "${AGENT_TOOLS_OFF[@]}" --file "$ROOT/$template" >"$rendered" \
      && jq -e '[.. | objects | .command? | strings] | all(test("ai-memory|herdr") | not)' "$rendered" >/dev/null; then
      pass "$template renders valid hooks without ai-memory and herdr"
    else
      err "$template keeps hooks for absent tools or renders invalid JSON"
    fi
  done
}

check_memory_hook_template() {
  local template="$1" agent="$2" empty="$3" rendered="$TMP/$2-hooks.json"
  if chezmoi "${SRC[@]}" execute-template "${AGENT_TOOLS_OFF[@]}" --file "$ROOT/$template" >"$rendered" \
    && jq -e --argjson empty "$empty" '. == $empty' "$rendered" >/dev/null; then
    pass "$agent keeps a valid empty document without ai-memory"
  else
    err "$agent renders invalid hooks without ai-memory"
  fi
  if chezmoi "${SRC[@]}" execute-template "${AGENT_TOOLS_ON[@]}" --file "$ROOT/$template" >"$rendered"; then
    check_hook_document_policy "$agent" "$rendered" \
      "--event session-start --agent $agent" "--event stop --agent $agent"
  else
    err "$agent hook render failed"
  fi
}

check_foreground_wait_guard() {
  local guard="$ROOT/dot_claude/hooks/executable_foreground-wait-guard.sh"
  local out='/tmp/claude-1000/-home-dev-app/0f67464a/tasks/b1ct0smbn.output'
  local want background command got failed=0
  while IFS='|' read -r -d '' want background command; do
    got=0
    jq -n --arg command "$command" --argjson background "$background" \
      '{tool_name: "Bash", tool_input: {command: $command, run_in_background: $background}}' \
      | "$guard" 2>/dev/null || got=$?
    [[ "$got" == "$want" ]] && continue
    err "foreground wait guard returned $got, expected $want: $command"
    failed=1
  done < <(printf '%s\0' \
    '2|false|sleep 30' \
    '2|false|sleep 110; tail -4 /tmp/render.log' \
    $'2|false|# wait for boot\nsleep 1m && adb devices' \
    "2|false|for i in \$(seq 1 20); do grep -q '^exit' $out && break; sleep 5; done; cat $out" \
    "2|false|O=$out; for i in \$(seq 11); do [ -s \"\$O\" ] && break; sleep 5; done; cat \$O" \
    "2|false|P=${out%/*}; timeout 80 bash -c \"until grep -q real \$P/b1ct0smbn.output; do sleep 3; done\"" \
    '0|true|sleep 300' \
    "0|true|until grep -q done $out; do sleep 5; done" \
    '0|false|sleep 29; ls' \
    '0|false|sleep 30 && curl -s localhost:3000 &' \
    "0|false|echo \"for the logs\"; sleep 2; cat $out; echo \"all done\"" \
    $'0|false|cat > wait.sh <<\'END-FILE\'\nsleep 60\nwhile true; do cat /tmp/x/tasks/b1.output; sleep 5; done\nEND-FILE\nbash -n wait.sh' \
    '0|false|bun run dev & sleep 45; curl -s localhost:3000' \
    "0|false|for i in 1 2 3; do curl -sf localhost:3000 && break; sleep 2; done; cat $out" \
    "0|false|cat $out; sleep 5; tail -1 $out" \
    $'0|false|cat > wait.sh <<\'EOF\'\nsleep 60\nwhile ! grep -q ok /tmp/x/tasks/b1.output; do sleep 5; done\nEOF\nbash wait.sh' \
    '0|false|git commit -m "docs: explain sleep 60"')
  ((failed)) || pass 'foreground wait guard refuses long waits and allows normal commands'
}

check_agent_hook_policy() {
  local claude="$TMP/hook-policy-claude.json"
  local codex="$TMP/hook-policy-codex.json"
  local cursor="$TMP/hook-policy-cursor.json"
  local grok="$TMP/hook-policy-grok.json"
  local pi_settings="$ROOT/dot_pi/agent/settings.json"
  local extension

  if chezmoi "${SRC[@]}" execute-template "${AGENT_TOOLS_ON[@]}" --file "$ROOT/dot_claude/settings.json.tmpl" >"$claude"; then
    check_hook_document_policy 'Claude settings' "$claude" \
      'ai-attribution-gate.sh' 'foreground-wait-guard.sh' 'codegraph prompt-hook' \
      'herdr-agent-state.sh'
  else
    err 'Claude settings render failed'
  fi
  check_foreground_wait_guard
  if chezmoi "${SRC[@]}" execute-template "${AGENT_TOOLS_ON[@]}" --file "$ROOT/dot_codex/hooks.json.tmpl" >"$codex"; then
    check_hook_document_policy 'Codex hooks' "$codex" \
      'herdr-agent-state.sh'
  else
    err 'Codex hooks render failed'
  fi
  if chezmoi "${SRC[@]}" execute-template "${AGENT_TOOLS_ON[@]}" --file "$ROOT/dot_cursor/hooks.json.tmpl" >"$cursor"; then
    check_hook_document_policy 'Cursor hooks' "$cursor" \
      '--event stop --agent cursor' '--event session-start --agent cursor'
  else
    err 'Cursor hooks render failed'
  fi
  if chezmoi "${SRC[@]}" execute-template "${AGENT_TOOLS_ON[@]}" --file "$ROOT/dot_grok/hooks/ai-memory.json.tmpl" >"$grok"; then
    check_hook_document_policy 'Grok hooks' "$grok" '--event session-start --agent grok'
  else
    err 'Grok hooks render failed'
  fi

  if jq -e '.packages | any(contains("pi-kit")) and all(test("pickcheck|complexity-gate") | not)' \
    "$pi_settings" >/dev/null 2>&1; then
    pass 'Pi packages keep pi-kit without the pickcheck extension'
  else
    err 'Pi packages load the pickcheck extension or lost pi-kit'
  fi

  if extension="$(grep -ElR "$AGENT_HOOK_FORBIDDEN_PATTERN" \
    "$ROOT/dot_pi/agent/extensions" "$ROOT/dot_omp/agent/extensions")"; then
    err "managed extensions run an automatic complexity or delegation hook: ${extension//"$ROOT/"/}"
  else
    pass 'managed Pi and OMP extensions have no complexity or delegation hook'
  fi

  chezmoi "${SRC[@]}" execute-template --file "$ROOT/dot_config/opencode/private_opencode.jsonc.tmpl" >"$TMP/opencode.json"
  check_opencode_hook_policy "$TMP/opencode.json" 'OpenCode config'
  if [[ "$(cd "$ROOT/dot_config/opencode" && find . -mindepth 1 | LC_ALL=C sort)" == $'./AGENTS.md.tmpl\n./private_opencode.jsonc.tmpl' ]]; then
    pass 'OpenCode source manages only its global config and instructions'
  else
    err 'OpenCode source manages unexpected files'
  fi

  if grep -Eq "$AGENT_HOOK_FORBIDDEN_PATTERN" "$ROOT/dot_config/git/hooks/executable_hook-dispatch"; then
    err 'global Git hook dispatcher runs pickcheck in every repository'
  else
    pass 'global Git hook dispatcher leaves pickcheck to repository-local hooks'
  fi

  if awk '
    /^\[compat\.claude\]$/ { active=1; next }
    /^\[/ { active=0 }
    active && /^hooks[[:space:]]*=[[:space:]]*false$/ { disabled=1 }
    END { exit disabled ? 1 : 0 }
  ' "$ROOT/dot_grok/config.toml.tmpl"; then
    pass 'Grok keeps Claude hook compatibility enabled'
  else
    err 'Grok disables the Claude hook source'
  fi

  check_absent_hook_tools
  check_memory_hook_template private_dot_copilot/hooks/private_ai-memory.json.tmpl copilot-cli '{"version":1,"hooks":{}}'
  check_memory_hook_template dot_gemini/config/private_hooks.json.tmpl antigravity-cli '{}'
  check_hook_policy_detection
  check_private_terms_gate
}

# The dispatcher blocks private work terms only in the public dotfiles
# repository. Seed a fake term and require rejection on every gated path.
check_private_terms_gate() {
  local dispatch="$TMP/private-terms/hook-dispatch" repo="$TMP/private-terms/repo"
  local home="$TMP/private-terms/home" zero=0000000000000000000000000000000000000000 one two three four
  rm -rf "$TMP/private-terms"
  mkdir -p "$repo" "$home/.config/chezmoi"
  cp "$ROOT/dot_config/git/hooks/executable_hook-dispatch" "$dispatch"
  run_gate() { (cd "$repo" && HOME="$home" bash "$dispatch" "$@") >/dev/null 2>&1; }
  push_gate() { run_gate pre-push origin x <<<"refs/heads/main $2 refs/heads/main $1"; }
  fixture_git() { git -C "$repo" -c core.hooksPath=/dev/null -c user.name=t -c user.email=t@example.com "$@"; }
  git init -q -b main "$repo"
  git -C "$repo" remote add origin git@github.com:ElbertePlinio/dotfiles.git
  printf 'clean\n' >"$repo/a.txt"
  git -C "$repo" add a.txt

  run_gate pre-commit && err 'private-terms gate allows a commit without a term list' \
    || pass 'private-terms gate blocks a commit without a term list'
  printf '# comment\n\nzz-private-term\n' >"$home/.config/chezmoi/private-terms"
  run_gate pre-commit && pass 'private-terms gate allows a clean staged change' \
    || err 'private-terms gate blocks a clean staged change'

  printf 'has ZZ-Private-Term\n' >"$repo/a.txt"
  git -C "$repo" add a.txt
  run_gate pre-commit && err 'private-terms gate allows a staged private term' \
    || pass 'private-terms gate blocks a staged private term'
  printf 'docs: mention zz-private-term\n' >"$TMP/private-terms/msg"
  run_gate commit-msg "$TMP/private-terms/msg" && err 'private-terms gate allows a private term in a message' \
    || pass 'private-terms gate blocks a private term in a message'

  fixture_git commit -qm t
  one="$(git -C "$repo" rev-parse HEAD)"
  push_gate "$zero" "$one" && err 'private-terms gate allows a push with a private term' \
    || pass 'private-terms gate blocks a push with a private term'
  fixture_git commit -q --allow-empty -m 'chore: tidy' -m '- zz-private-term'
  two="$(git -C "$repo" rev-parse HEAD)"
  push_gate "$one" "$two" && err 'private-terms gate allows a private term in a message bullet' \
    || pass 'private-terms gate blocks a private term in a message bullet'
  fixture_git switch -qc side && fixture_git commit -q --allow-empty -m side && fixture_git switch -q main
  fixture_git merge -q --no-ff --no-commit side >/dev/null 2>&1
  printf 'zz-private-term\n' >"$repo/m.txt"
  git -C "$repo" add m.txt && fixture_git commit -qm merge
  three="$(git -C "$repo" rev-parse HEAD)"
  push_gate "$two" "$three" && err 'private-terms gate allows a private term added in a merge' \
    || pass 'private-terms gate blocks a private term added in a merge'
  printf 'x\n' >"$repo/zz-private-term.txt"
  git -C "$repo" add zz-private-term.txt && fixture_git commit -qm add
  four="$(git -C "$repo" rev-parse HEAD)"
  git -C "$repo" rm -q zz-private-term.txt
  run_gate pre-commit && pass 'private-terms gate allows removing a file named with a term' \
    || err 'private-terms gate blocks removing a file named with a term'
  fixture_git commit -qm remove
  push_gate "$four" "$(git -C "$repo" rev-parse HEAD)" && pass 'private-terms gate allows pushing a removal' \
    || err 'private-terms gate blocks pushing a removal'

  # A clean push still hands its refs to the repository's own pre-push hook.
  printf '#!/bin/sh\ncat >"%s"\n' "$TMP/private-terms/pushed" >"$repo/.git/hooks/pre-push"
  chmod +x "$repo/.git/hooks/pre-push"
  printf 'zz-other-term\n' >"$home/.config/chezmoi/private-terms"
  if push_gate "$zero" "$one" && grep -Fq "refs/heads/main $one" "$TMP/private-terms/pushed" 2>/dev/null; then
    pass 'private-terms gate passes push refs to the local pre-push hook'
  else
    err 'private-terms gate loses push refs before the local pre-push hook'
  fi

  printf 'zz-private-term\n' >"$home/.config/chezmoi/private-terms"
  printf 'again ZZ-Private-Term\n' >"$repo/a.txt"
  git -C "$repo" add a.txt
  git -C "$repo" remote set-url origin https://github.com/elberteplinio/dotfiles/
  run_gate pre-commit && err 'private-terms gate misses a lowercase https origin' \
    || pass 'private-terms gate matches a lowercase https origin'
  git -C "$repo" remote set-url origin git@github.com:someone/other.git
  run_gate pre-commit && pass 'private-terms gate leaves other repositories alone' \
    || err 'private-terms gate blocks other repositories'
  unset -f run_gate push_gate fixture_git
}

# OpenCode loads pickcheck as a plugin package rather than a hook command.
# Only that plugin is removed; the ai-memory MCP server must survive.
check_opencode_hook_policy() {
  local config="$1" label="$2"
  if ! jq -e . "$config" >/dev/null 2>&1; then
    err "$label is missing or not strict JSON: $config"
  elif jq -e '.plugin // [] | any(test("pickcheck|complexity-gate"))' "$config" >/dev/null; then
    err "$label loads the pickcheck plugin"
  else
    pass "$label does not load the pickcheck plugin"
  fi
  if jq -e '.mcp["ai-memory"] == {type: "remote", url: "http://127.0.0.1:49374/mcp", enabled: true}' \
    "$config" >/dev/null 2>&1; then
    pass "$label keeps the ai-memory MCP server"
  else
    err "$label lost the ai-memory MCP server"
  fi
}

# A checker that never fails proves nothing: seed each forbidden hook and require
# rejection.
check_hook_policy_detection() {
  local fixture="$TMP/hook-policy-fixture.json" command
  for command in 'pickcheck hook claude' "$HOME/.local/bin/agent-delegation-gate"; do
    jq -n --arg command "$command" \
      '{hooks: {Stop: [{hooks: [{type: "command", command: $command}]}]}}' >"$fixture"
    if (fail=0; check_hook_document_policy fixture "$fixture" >/dev/null 2>&1; [[ "$fail" -ne 0 ]]); then
      pass "hook policy rejects seeded hook: ${command##*/}"
    else
      err "hook policy accepted seeded hook: ${command##*/}"
    fi
  done
  jq '.plugin = ["@pickforge/pickcheck"] | del(.mcp)' \
    "$TMP/opencode.json" >"$fixture"
  if (fail=0; check_opencode_hook_policy "$fixture" fixture >/dev/null 2>&1; [[ "$fail" -ne 0 ]]) \
    && [[ "$(check_opencode_hook_policy "$fixture" fixture 2>&1 | grep -c '^ERR')" -eq 2 ]]; then
    pass 'OpenCode policy rejects a seeded complexity plugin and a lost MCP server'
  else
    err 'OpenCode policy accepted a seeded complexity plugin or lost MCP server'
  fi
}

# The managed enforce file is the source of the mode the hook worker resolves.
check_managed_workflow_mode() {
  local managed="$ROOT/dot_config/pickforge-lanes/workflow.json"
  local claude_settings="$TMP/workflow-claude-settings.json"

  need "$managed"
  if [[ -f "$managed" ]] && jq -e '.mode == "enforce"' "$managed" >/dev/null 2>&1; then
    pass 'managed Pickforge Lanes workflow selects enforce mode'
  else
    err 'managed Pickforge Lanes workflow mode is missing or not enforce'
  fi

  if chezmoi "${SRC[@]}" execute-template --file "$ROOT/dot_claude/settings.json.tmpl" \
      >"$claude_settings" \
    && jq -e '[.. | objects | .command? | strings] | all(contains("pickforge-lanes") | not)' \
      "$claude_settings" >/dev/null; then
    pass 'Claude settings register no Lanes hooks; Claude Code does not use Lanes'
  else
    err 'Claude settings still register a Lanes hook'
  fi
}

check_live_coding_memory() {
  local live
  for live in "$HOME/.claude/settings.json" "$HOME/.codex/hooks.json"; do
    [[ -f "$live" ]] || continue
    if mcp_ignored "$live"; then
      echo "SKIP memory settings ignored locally, verify manually: $live"
      continue
    fi
    # Exclude explicit server commands outside the hooks object.
    if ! jq -e '[.hooks | .. | objects | .command? | strings] | all(contains("ai-memory") | not)' "$live" >/dev/null; then
      err "live coding hooks still invoke automatic memory: $live"
    fi
    if [[ "$live" == "$HOME/.claude/settings.json" ]] && ! jq -e '.autoMemoryEnabled == false' "$live" >/dev/null; then
      err 'Claude auto memory is not disabled'
    fi
  done
  # The user owns config.toml. Inspect the effective default without printing it.
  if active_harness codex && command -v codex >/dev/null && [[ -f "$HOME/.codex/config.toml" ]]; then
    if ! (cd "$HOME" && codex features list 2>/dev/null) \
        | awk '$1 == "memories" { off = ($NF == "false") } END { exit !off }'; then
      err 'Could not verify that Codex memories are disabled'
    fi
  fi
}

check_live_agent_hook_policy() {
  local live commands
  check_live_coding_memory

  for live in "$HOME/.claude/settings.json" "$HOME/.codex/hooks.json" "$HOME/.cursor/hooks.json"; do
    [[ -f "$live" ]] || continue
    if ! commands="$(hook_commands "$live" 2>/dev/null)"; then
      err "live hooks are not valid JSON: $live"
    elif grep -Fq 'pickforge-lanes' <<<"$commands"; then
      err "live hooks still run Lanes automatically: $live"
    elif grep -Eq "$AGENT_HOOK_FORBIDDEN_PATTERN" <<<"$commands"; then
      err "live hooks still run complexity or delegation automatically: $live"
    else
      pass "live hooks have no automatic complexity or delegation hook: $live"
    fi
  done

  if [[ -f "$HOME/.pi/agent/settings.json" ]] \
    && jq -e '.packages // [] | any(test("pickcheck|complexity-gate"))' "$HOME/.pi/agent/settings.json" >/dev/null 2>&1; then
    err 'live Pi settings still load the pickcheck extension'
  else
    pass 'live Pi settings do not load the pickcheck extension'
  fi

  local config="$HOME/.config/opencode/opencode.jsonc"
  if [[ -f "$config" ]] && ! mcp_ignored "$config"; then
    check_opencode_hook_policy "$config" 'live OpenCode config'
  fi

  check_live_grok_hooks
}

check_live_grok_hooks() {
  if ! command -v grok >/dev/null && ! active_harness grok; then
    echo 'SKIP optional Grok runtime unavailable'
  elif grok inspect --json 2>/dev/null | jq -e --arg pattern "$AGENT_HOOK_FORBIDDEN_PATTERN" '
    [.hooks[] | select((.target // "") + " " + (.command // "") | test($pattern))] | length == 0
  ' >/dev/null; then
    pass 'Grok loads no complexity or delegation hook'
  else
    err 'Grok loads a complexity or delegation hook, or inspection failed'
  fi
}
