echo "== agent-config-sync checks =="
echo "source: $ROOT"

SHARED=(
  .chezmoitemplates/agents-shared.md
  .chezmoitemplates/codex-behavior-override.md
)
HARNESS=(
  'dot_codex/AGENTS.md.tmpl|# Codex|# Claude'
  'dot_grok/AGENTS.md.tmpl|# Grok|# Codex'
  'dot_pi/agent/AGENTS.md.tmpl|# Pi|# Codex'
  'dot_omp/agent/AGENTS.md.tmpl|# OMP|# Codex'
)
# Size ratchet: the shared policy shrank deliberately (2026-07); the budget stops
# it regrowing. Raise only with an explicit decision, never to make a check pass.
SHARED_MAX_BYTES=6950

ADAPTER_BUDGETS=(
  'dot_claude/CLAUDE.md.tmpl|3800'
  'dot_codex/AGENTS.md.tmpl|2000'
  'dot_grok/AGENTS.md.tmpl|700'
  'dot_pi/agent/AGENTS.md.tmpl|1800'
  'dot_omp/agent/AGENTS.md.tmpl|2800'
)

STALE_PI_FLOW_PATHS=(
  dot_pi/agent/extensions/model-flow.ts
  dot_pi/agent/agents/encrypted_coder.md.age
  dot_pi/agent/agents/encrypted_git.md.age
  dot_pi/agent/agents/encrypted_planner.md.age
  dot_pi/agent/agents/encrypted_reviewer.md.age
)

TMPDIR_ROOT="${TMPDIR:-/tmp}"; TMPDIR_ROOT="${TMPDIR_ROOT%/}"
TMP="$(mktemp -d "${TMPDIR_ROOT}/agent-config-sync.XXXXXX")"
DEST="$(mktemp -d "${TMPDIR_ROOT}/chezmoi-dest.XXXXXX")"
trap 'rm -rf "$TMP" "$DEST"; rm -f "$OMP_MCP" "$MANIFEST"' EXIT
render() { chezmoi "${SRC[@]}" execute-template --file "$1" >"$2"; }

check_os_gating() {
  local darwin_ignore="$TMP/chezmoiignore-darwin" linux_ignore="$TMP/chezmoiignore-linux"
  local target
  if chezmoi "${SRC[@]}" --override-data '{"chezmoi":{"os":"darwin"}}' \
      execute-template --file .chezmoiignore >"$darwin_ignore" \
    && chezmoi "${SRC[@]}" --override-data '{"chezmoi":{"os":"linux"}}' \
      execute-template --file .chezmoiignore >"$linux_ignore"; then
    for target in .p10k.zsh .XCompose '.config/environment.d/**' '.config/omarchy/**'; do
      grep -Fxq "$target" "$darwin_ignore" \
        || err "Darwin ignore render missing Linux target: $target"
      if grep -Fxq "$target" "$linux_ignore"; then
        err "Linux ignore render excludes Linux target: $target"
      fi
    done
    pass 'OS-simulated ignore renders gate Linux desktop targets on Darwin only'
  else
    err 'OS-simulated .chezmoiignore render failed'
  fi

  local darwin_managed="$TMP/managed-darwin" linux_managed="$TMP/managed-linux"
  if chezmoi "${SRC[@]}" --override-data '{"chezmoi":{"os":"darwin"}}' \
      managed --path-style=relative >"$darwin_managed" \
    && chezmoi "${SRC[@]}" --override-data '{"chezmoi":{"os":"linux"}}' \
      managed --path-style=relative >"$linux_managed"; then
    if ! grep -Fxq '.config/environment.d/50-sudo-askpass.conf' "$darwin_managed" \
      && grep -Fxq '.config/environment.d/50-sudo-askpass.conf' "$linux_managed" \
      && ! grep -Fxq '.XCompose' "$darwin_managed" \
      && grep -Fxq '.XCompose' "$linux_managed"; then
      pass 'OS-simulated managed sets exclude Linux-gated targets on Darwin only'
    else
      err 'OS-simulated managed sets do not reflect dual-OS gating'
    fi
  else
    err 'OS-simulated managed enumeration failed'
  fi
}

check_local_ignore() {
  local home="$TMP/local-ignore-home" out="$TMP/chezmoiignore-local"
  local data="{\"chezmoi\":{\"homeDir\":\"$home\"}}"
  local -a machine=(env -u AGENT_CONFIG_SYNC_SOURCE_CHECK chezmoi "${SRC[@]}" --override-data "$data")
  mkdir -p "$home/.config/chezmoi"
  if "${machine[@]}" execute-template --file .chezmoiignore >"$out" \
    && ! grep -Fxq 'zz-local-only.json' "$out"; then
    pass 'ignore render works without a machine-local list'
  else
    err 'ignore render fails or adds patterns without a machine-local list'
  fi
  printf 'zz-local-only.json\n' >"$home/.config/chezmoi/ignore.local"
  if "${machine[@]}" execute-template --file .chezmoiignore >"$out" \
    && grep -Fxq 'zz-local-only.json' "$out"; then
    pass 'ignore render adds machine-local patterns'
  else
    err 'ignore render misses machine-local patterns'
  fi
  if AGENT_CONFIG_SYNC_SOURCE_CHECK=1 chezmoi "${SRC[@]}" --override-data "$data" \
      execute-template --file .chezmoiignore >"$out" \
    && ! grep -Fxq 'zz-local-only.json' "$out"; then
    pass 'source checks skip machine-local ignore patterns'
  else
    err 'source checks apply machine-local ignore patterns'
  fi
}

check_portable_home_literals() {
  local needle='/home/'dev path unexpected=0
  while IFS= read -r path; do
    err "literal Linux home in source: $path"
    unexpected=1
  done < <(rg -l --hidden --glob '!.git' --glob '!.git/**' --glob '!*.age' "$needle" . | sed 's#^\./##')
  [[ "$unexpected" -eq 0 ]] && pass 'no literal Linux home in source'
  return 0
}

# Persistent state for isolated temp destination applies (not live HOME).
TMP_SRC=("${SRC[@]}" --persistent-state "$TMP/temp-state.boltdb")

if python3 -IB "$ROOT/scripts/test-kickoff-pilot.py" >"$TMP/kickoff-pilot.log" 2>&1; then
  pass "kickoff bounds retries and requires recovery proof"
else
  err "kickoff pilot tests failed"
  cat "$TMP/kickoff-pilot.log" >&2
fi
if python3 -IB "$ROOT/scripts/test-merge-window.py" >"$TMP/merge-window.log" 2>&1; then
  pass "merge windows isolate destinations and reject stale owners"
else
  err "merge window tests failed"
  cat "$TMP/merge-window.log" >&2
fi
if python3 -IB "$ROOT/scripts/test-devloop-packages.py" >"$TMP/devloop-packages.log" 2>&1; then
  pass "package updates keep one PR per app and leave checkouts alone"
else
  err "package update tests failed"
  cat "$TMP/devloop-packages.log" >&2
fi
if python3 -IB "$ROOT/scripts/test-devloop-alert.py" >"$TMP/devloop-alert.log" 2>&1; then
  pass "CI alerts fire once per real failure and skip jobs that never started"
else
  err "CI alert tests failed"
  cat "$TMP/devloop-alert.log" >&2
fi
if python3 -IB "$ROOT/scripts/test-devloop-ci.py" >"$TMP/devloop-ci.log" 2>&1; then
  pass "the CI controller never reports a pass that did not run"
else
  err "CI controller tests failed"
  cat "$TMP/devloop-ci.log" >&2
fi
if python3 -IB "$ROOT/scripts/test-devloop-land.py" >"$TMP/devloop-land.log" 2>&1; then
  pass "devloop-land preserves CAS, batching, bisect, migration, and recovery invariants"
else
  err "devloop-land tests failed"
  cat "$TMP/devloop-land.log" >&2
fi
if python3 -IB "$ROOT/scripts/test-devloop-release.py" >"$TMP/devloop-release.log" 2>&1; then
  pass "devloop-release accepts verified local gates only on private personal repos"
else
  err "devloop-release tests failed"
  cat "$TMP/devloop-release.log" >&2
fi
if python3 -IB "$ROOT/scripts/test-devloop-perf-demon.py" >"$TMP/devloop-perf-demon.log" 2>&1; then
  pass "Perf Demon cancels linear drift under ABBA and catches surviving diff mutants"
else
  err "devloop-perf-demon tests failed"
  cat "$TMP/devloop-perf-demon.log" >&2
fi
check_retired_target_removals
check_active_retired_references
check_retired_reference_scanner_regressions
check_apply_guard
check_coowned_instructions
check_sync_command_flow
check_mcp_registration
check_pickforge_lanes_deployment
if python3 "$ROOT/scripts/test-lanes-hooks-config.py" >"$TMP/lanes-hooks-config.log" 2>&1; then
  pass "Codex and Claude omit Lanes hooks and retain optional integrations"
else
  err "Optional hook configuration tests failed"
fi
if python3 "$ROOT/scripts/test-device-pass-report.py" >"$TMP/device-pass-report.log" 2>&1; then
  pass "device-pass reports confine evidence, validate images, and export standalone HTML"
else
  err "device-pass report renderer tests failed"
  cat "$TMP/device-pass-report.log" >&2
fi
check_agent_hook_policy
check_managed_workflow_mode
check_doctor_sources
check_os_gating
check_local_ignore
check_portable_home_literals

for f in "${SHARED[@]}"; do need "$f"; done

shared_bytes="$(chezmoi "${SRC[@]}" execute-template '{{ template "agents-shared.md" . }}' | wc -c)"
if ((shared_bytes <= SHARED_MAX_BYTES)); then
  pass "shared policy size ${shared_bytes} bytes (budget ${SHARED_MAX_BYTES})"
else
  err "shared policy size ${shared_bytes} bytes exceeds ${SHARED_MAX_BYTES}-byte regression budget"
fi

if render .chezmoitemplates/agents-shared.md "$TMP/agents-shared.md"; then
  pass 'shared template renders'
else
  err 'shared template render failed'
fi

if python3 "$ROOT/scripts/test-agent-scopes.py" >"$TMP/scopes.log" 2>&1; then
  pass 'Scoped commands protect edits and restore prior state'
else
  err 'Scoped configuration tests failed'
  cat "$TMP/scopes.log" >&2
fi

if python3 "$ROOT/scripts/test-agent-route.py" >"$TMP/agent-route.log" 2>&1; then
  pass 'Task routing respects effort, capacity and author independence'
else
  err 'Agent routing tests failed'
fi

if python3 -IB "$ROOT/scripts/test-t3-workers.py" >"$TMP/t3-workers.log" 2>&1; then
  pass 'Remote workers route by state and run each queued job once'
else
  err 'Remote worker tests failed'
  cat "$TMP/t3-workers.log" >&2
fi

if python3 -IB "$ROOT/scripts/test-boat-render.py" >"$TMP/boat-render.log" 2>&1; then
  pass 'Remote renders stay within the plan pace and delete their sandboxes'
else
  err 'Remote render tests failed'
  cat "$TMP/boat-render.log" >&2
fi

if python3 -IB "$ROOT/scripts/test-agent-metrics.py" >"$TMP/agent-metrics.log" 2>&1; then
  pass 'Delivery metrics count merged work and answered decisions once'
else
  err 'Delivery metrics tests failed'
  cat "$TMP/agent-metrics.log" >&2
fi

for routing_rule in \
  'Write everything for GitHub in English, in every public or private repository' \
  'In private chat, answer me in Brazilian Portuguese.' \
  'A lead, worker, effort or reviewer I explicitly request takes precedence' \
  '~/.agents/skills/kickoff/references/delegation.md' \
  'Do not delegate automatically for discussion, investigation or PR review.' \
  'Never switch accounts or buy overflow.' \
  'Stop only processes you started' \
  'claims to check, not orders' \
  'publishing stay drafts for me to submit' \
  'Never edit or merge devloop-release PRs.' \
  'Never merge a PR without my explicit confirmation in this conversation. Reviews, kickoff, full-send and full-stop never grant it.' \
  'Never merge failing checks, even flaky ones.' \
  'Use Helium or my desktop only when I ask.' \
  'Never expose, commit, or send secrets or private production data.' \
  'No model family reviews its own work.' \
  'Use review-loop for routine changes and council for T2' \
  'Run PickCheck before a push or PR, not per edit, commit or review.'; do
  grep -Fq "$routing_rule" "$TMP/agents-shared.md" \
    || err "shared routing policy missing: $routing_rule"
done
for routing_rule in \
  '`agent-route JOB --project ROOT`' \
  'Never switch accounts or buy overflow.' \
  'Use xhigh only after a verified gap at high.' \
  'Exclude every author family.'; do
  grep -Fq "$routing_rule" dot_agents/skills/kickoff/references/delegation.md \
    || err "delegation reference missing: $routing_rule"
done
for policy in full-send/SKILL.md kickoff/SKILL.md kickoff/references/delivery.md babysit-pr/SKILL.md takeover/private_SKILL.md; do
  grep -Fq 'explicit confirmation for this PR in this conversation' "dot_agents/skills/$policy" \
    || err "merge consent missing from $policy"
done
for retired_rule in \
  'lanes_models' \
  'pickforge-lanes' \
  'Sol is the default reviewer' \
  'orchestrates rather than doing the substantive implementation' \
  'Create a planned Pickforge Lanes task before substantive implementation' \
  'Direct work by the lead is fine when it is tiny' \
  'defined sensitive work takes two' \
  'Use model-backed assessment attempts for read-only planning and investigation' \
  'Before committing code to publish' \
  'Always use openai-codex/gpt-6-astra at low effort to execute device-pass'; do
  grep -Fq "$retired_rule" "$TMP/agents-shared.md" \
    && err "shared policy keeps retired delegation rule: $retired_rule"
done
if grep -Fq 'before completing every coding or code-review task' dot_agents/skills/pickcheck/SKILL.md \
  || grep -Fq 'Stop hook' dot_agents/skills/pickcheck/references/output.md \
  || ! grep -Fq 'pickcheck check --base origin/main --fail-on new,worsened,unmatched --format json' dot_agents/skills/pickcheck/SKILL.md \
  || ! grep -Fq 'exits 2; fetch the base branch' dot_agents/skills/pickcheck/SKILL.md \
  || grep -Fq 'xargs -0 -r pickcheck check' dot_agents/skills/pickcheck/SKILL.md; then
  err 'pickcheck skill requires automatic runs or lacks the fail-safe --base command'
else
  pass 'pickcheck skill is a manual pre-publication check'
fi
unset retired_rule
if ! grep -Fq 'gpt-6-astra' dot_agents/skills/device-pass/SKILL.md \
  && grep -Fq 'Confirm the worker has the required browser/device tools before spawning' dot_agents/skills/device-pass/SKILL.md \
  && ! grep -Fq 'Pi lanes' dot_agents/skills/device-pass/SKILL.md; then
  pass 'device-pass leaves model choice open and checks worker tool access'
else
  err 'device-pass pins a model or is missing its worker tool check'
fi
for routing_adapter in dot_codex/AGENTS.md.tmpl dot_pi/agent/AGENTS.md.tmpl dot_grok/AGENTS.md.tmpl dot_omp/agent/AGENTS.md.tmpl; do
  routing_render="$TMP/routing-$(basename "$(dirname "$routing_adapter")")-$(basename "$routing_adapter")"
  if render "$routing_adapter" "$routing_render" \
    && grep -Fq '~/.agents/skills/kickoff/references/delegation.md' "$routing_render"; then
    pass "shared routing policy reaches $routing_adapter"
  else
    err "shared routing policy missing from $routing_adapter"
  fi
done
unset routing_rule routing_adapter routing_render

# Claude Code runs Anthropic models natively and other providers through T3 delegate_task or its codex skill, never Lanes.
claude_render="$TMP/routing-claude-CLAUDE.md"
if render dot_claude/CLAUDE.md.tmpl "$claude_render" \
  && [[ "$(grep -c 'Make the smallest clean change that solves the problem' "$claude_render" || true)" -eq 1 ]] \
  && grep -Fq 'AgentMemory' "$claude_render" \
  && grep -Fq 'Use native agents for Anthropic tasks.' "$claude_render" \
  && grep -Fq 'Use review-loop for routine changes and council for T2' "$claude_render" \
  && ! grep -Eq 'lanes_|pickforge-lanes|Lanes registers' "$claude_render"; then
  pass 'Claude adapter keeps neutral shared policy, routes independent reviews through review-loop, and avoids Lanes'
else
  err 'Claude adapter lost neutral shared policy or still routes through Lanes'
fi
unset claude_render

check_manifest_and_sources
check_mcp_registry_and_config
check_runtime_exclusions

for entry in "${HARNESS[@]}"; do
  IFS='|' read -r path want forbid <<<"$entry"
  if [[ ! -f "$path" ]]; then err "missing: $path"; continue; fi
  grep -Fq 'template "agents-shared.md"' "$path" \
    || err "missing shared include: $path"
  for bad in 'Make the smallest clean change that solves the problem' 'names, model IDs, and technical terms' 'AgentMemory'; do
    grep -Fq "$bad" "$path" && err "duplicate shared policy in $path: $bad"
  done
  out="$TMP/$(echo "$path" | tr '/' '_')"
  if ! render "$path" "$out"; then err "render failed: $path"; continue; fi
  pass "rendered $path"
  grep -Fq "$want" "$out" || err "missing heading in $path: $want"
  grep -Fq "$forbid" "$out" && err "forbidden heading in $path: $forbid"
  [[ "$(grep -c 'Make the smallest clean change that solves the problem' "$out" || true)" -eq 1 ]] || err "shared intro count != 1 in $path"
  grep -Fq 'AgentMemory' "$out" || err "missing AgentMemory in $path"
done

for entry in "${ADAPTER_BUDGETS[@]}"; do
  IFS='|' read -r path budget <<<"$entry"
  bytes="$(wc -c <"$path")"
  if ((bytes <= budget)); then
    pass "adapter source size ${path}: ${bytes} bytes (budget ${budget})"
  else
    err "adapter source size ${path}: ${bytes} bytes exceeds ${budget}-byte regression budget"
  fi
done

zsh_claude_wrapper="$(awk '
  /^claude\(\) \{/ { in_function=1 }
  in_function { print }
  in_function && /^}/ { exit }
' .chezmoitemplates/zshrc-common)"
zsh_codex_wrapper="$(awk '
  /^codex\(\) \{/ { in_function=1 }
  in_function { print }
  in_function && /^}/ { exit }
' .chezmoitemplates/zshrc-common)"
bash_claude_wrapper="$(awk '
  /^claude\(\) \{/ { in_function=1 }
  in_function { print }
  in_function && /^}/ { exit }
' private_dot_bashrc)"
if grep -Fq 'command claude --dangerously-skip-permissions "$@"' <<<"$zsh_claude_wrapper" \
  && grep -Fq 'command codex --yolo "$@"' <<<"$zsh_codex_wrapper" \
  && grep -Fq 'command claude --dangerously-skip-permissions "$@"' <<<"$bash_claude_wrapper"; then
  pass 'zsh and bash wrappers use unrestricted global Claude/Codex commands'
else
  err 'zsh or bash global wrapper contract mismatch'
fi
unset zsh_claude_wrapper zsh_codex_wrapper bash_claude_wrapper

launch_preflight_ok=1
for shell_source in .chezmoitemplates/zshrc-common private_dot_bashrc; do
  grep -Fq '"$HOME/.local/bin/agent-harness-preflight" "$harness"' "$shell_source" \
    || launch_preflight_ok=0
  for harness in claude codex grok pi omp; do
    grep -Fq "_agent_harness_preflight $harness \"\${1:-}\" || return" "$shell_source" \
      || launch_preflight_ok=0
  done
done
if [[ "$launch_preflight_ok" -eq 1 ]]; then
  pass 'zsh and bash agent-session wrappers gate every managed harness on preflight'
else
  err 'a managed harness agent-session wrapper bypasses preflight'
fi
unset launch_preflight_ok shell_source harness

if [[ -f .chezmoitemplates/zshrc-linux ]]; then
  linux_claude_codex="$(awk '
    /^claude-codex\(\) \{/ { in_function=1 }
    in_function { print }
    in_function && /^}/ { exit }
  ' .chezmoitemplates/zshrc-linux)"
  if grep -Fq 'CLAUDE_CONFIG_DIR="$HOME/.claude"' <<<"$linux_claude_codex" \
    && grep -Fq 'ANTHROPIC_BASE_URL="http://127.0.0.1:8317"' <<<"$linux_claude_codex" \
    && grep -Fq 'ANTHROPIC_AUTH_TOKEN="$CLIPROXY_API_KEY"' <<<"$linux_claude_codex" \
    && grep -Fq 'ANTHROPIC_MODEL="$model"' <<<"$linux_claude_codex" \
    && grep -Fq 'ANTHROPIC_SMALL_FAST_MODEL="gpt-6.3-astra"' <<<"$linux_claude_codex" \
    && grep -Fq '"$HOME/.local/bin/claude" --dangerously-skip-permissions "$@"' <<<"$linux_claude_codex" \
    && ! grep -Fq '.claude-personal' <<<"$linux_claude_codex"; then
    pass 'Linux claude-codex preserves proxy/model behavior on the global Claude profile'
  else
    err 'Linux claude-codex proxy/model or global-profile contract mismatch'
  fi
  if render .chezmoitemplates/zshrc-linux "$TMP/zshrc-linux" \
    && zsh -n "$TMP/zshrc-linux"; then
    pass 'temporary Linux zsh template renders with valid syntax'
  else
    err 'temporary Linux zsh template render or syntax check failed'
  fi
  unset linux_claude_codex
else
  err 'missing: .chezmoitemplates/zshrc-linux'
fi
