TARGETS=(
  "$DEST/.config/opencode/AGENTS.md"
  "$DEST/.gemini/config/hooks.json" "$DEST/.copilot/hooks/ai-memory.json" "$DEST/.copilot/mcp-config.json"
  "$DEST/.copilot/copilot-instructions.md" "$DEST/.gemini/GEMINI.md"
  "$DEST/.zshenv" "$DEST/.zshrc" "$DEST/.bashrc"
  "$DEST/.claude/CLAUDE.md"
  "$DEST/.claude/settings.json"
  "$DEST/.codex/AGENTS.md"
  "$DEST/.grok/AGENTS.md" "$DEST/.pi/agent/AGENTS.md" "$DEST/.omp/agent/AGENTS.md"
  "$DEST/.omp/agent/config.yml" "$DEST/.omp/agent/mcp.json"
  "$DEST/.local/bin/agent-config-sync"
  "$DEST/.local/bin/agent-harness-preflight"
  "$DEST/.local/bin/pickforge-lanes-mcp"
  "$DEST/.config/agent-config-sync/doctor.json"
  "$DEST/.agents/skill-targets.json"
  "$DEST/.agents/mcp-targets.json"
)
# Claude-native skills are directories beside the symlink_ files; apply every one.
for skill_dir in "$ROOT"/dot_claude/skills/*/; do
  TARGETS+=("$DEST/.claude/skills/$(basename "$skill_dir")")
done
EXPECTED=(
  dot_config/opencode/AGENTS.md.tmpl
  private_dot_copilot/copilot-instructions.md.tmpl dot_gemini/modify_GEMINI.md.tmpl
  private_dot_zshenv.tmpl dot_zshrc.tmpl private_dot_bashrc
  dot_claude/CLAUDE.md.tmpl
  dot_claude/settings.json.tmpl
  dot_codex/AGENTS.md.tmpl
  dot_grok/AGENTS.md.tmpl dot_pi/agent/AGENTS.md.tmpl dot_omp/agent/AGENTS.md.tmpl
  dot_omp/agent/config.yml dot_omp/agent/mcp.json.tmpl
  dot_local/bin/executable_agent-config-sync
  dot_local/bin/executable_agent-harness-preflight
  dot_local/bin/executable_pickforge-lanes-mcp
  dot_config/agent-config-sync/doctor.json
  dot_agents/skill-targets.json.tmpl
  dot_agents/mcp-targets.json
)
if chezmoi "${TMP_SRC[@]}" --destination "$DEST" source-path "${TARGETS[@]}" >"$TMP/sp.txt" 2>"$TMP/sp.err"; then
  for e in "${EXPECTED[@]}"; do
    grep -Fq "$e" "$TMP/sp.txt" && pass "source-path $e" || err "source-path missing $e"
  done
else
  err "source-path failed: $(tr '\n' ' ' <"$TMP/sp.err")"
fi
chezmoi "${TMP_SRC[@]}" --destination "$DEST" --dry-run status >/dev/null 2>"$TMP/st.err" \
  && pass 'dry-run status (temp dest)' || err "dry-run status failed: $(tr '\n' ' ' <"$TMP/st.err")"

mkdir -p "$DEST/.grok" "$DEST/.codex" \
  "$DEST/.local/bin" "$DEST/.config/agent-config-sync" \
  "$DEST/.claude/rules" "$DEST/.claude/skills" \
  "$DEST/.grok/skills" \
  "$DEST/.pi/agent/skills" "$DEST/.omp/agent/skills" \
  "$DEST/.pi/agent/extensions" "$DEST/.omp/agent/extensions" \
  "$DEST/.agents/skills"
mkdir -p "$DEST/.gemini/config" "$DEST/.config/opencode" "$DEST/.copilot/hooks"
printf '%s\n' 'existing local instructions' >"$DEST/.gemini/GEMINI.md"
ln -s ../.codex/AGENTS.md "$DEST/.grok/AGENTS.md"

if ! chezmoi "${TMP_SRC[@]}" --destination "$DEST" apply "$DEST/.agents/skills" "${TARGETS[@]}"; then
  err 'temp seed apply (canonical skills / adapters) failed'
else
  grep -Fq 'Never expose, commit, or send secrets or private production data.' "$DEST/.claude/CLAUDE.md" \
    && pass 'temp global Claude profile applied' \
    || err 'temp global Claude profile missing hard limits'
  [[ -x "$DEST/.local/bin/agent-config-sync" ]] \
    && bash -n "$DEST/.local/bin/agent-config-sync" \
    && pass 'temp agent-config-sync applied' \
    || err 'temp agent-config-sync invalid'
  [[ ! -L "$DEST/.grok/AGENTS.md" ]] && grep -q '^# Grok' "$DEST/.grok/AGENTS.md" \
    && pass 'temp migration replaces Grok symlink safely' || err 'temp Grok symlink migration failed'
  grep -q '^# OMP' "$DEST/.omp/agent/AGENTS.md" \
    && ! grep -Fq 'CODING_AGENT_RULES.md' "$DEST/.omp/agent/AGENTS.md" \
    && pass 'temp OMP adapter applied without global CODING_AGENT_RULES load' \
    || err 'temp OMP adapter apply mismatch'
  cmp -s "$DEST/.omp/agent/config.yml" "$ROOT/dot_omp/agent/config.yml" \
    && pass 'temp OMP runtime config applied' || err 'temp OMP runtime config apply mismatch'
  jq -e --arg home "$HOME" '
    .mcpServers["agentmemory-vault"].args == [($home + "/AgentMemory/scripts/agent_memory_mcp.py")]
    and .mcpServers["cua-driver"].command == ($home + "/.local/bin/cua-driver")
  ' "$DEST/.omp/agent/mcp.json" >/dev/null \
    && pass 'temp OMP MCP config applied with rendered home paths' \
    || err 'temp OMP MCP config apply mismatch'
fi

PORTABLE_TARGETS=()
while IFS= read -r target; do
  PORTABLE_TARGETS+=("$target")
done < <(jq -r --arg dest "$DEST" '
  . as $root
  | .skills | to_entries[]
  | .key as $skill
  | .value[] as $harness
  | $root.harnesses[$harness] as $h
  | select($h.discovery == "symlink")
  | ($h.skills_root | sub("^~"; $dest)) + "/" + $skill
' "$MANIFEST")

if ((${#PORTABLE_TARGETS[@]})); then
  for target in "${PORTABLE_TARGETS[@]}"; do
    mkdir -p "$(dirname "$target")"
  done
  if chezmoi "${TMP_SRC[@]}" --destination "$DEST" apply "${PORTABLE_TARGETS[@]}"; then
    pass "temp applied ${#PORTABLE_TARGETS[@]} portable skill links"
  else
    err 'temp portable skill apply failed'
  fi
fi

check_live_portable_links "$DEST"

# Private source attributes must not change the installed names or expose the files.
if python3 - "$DEST" <<'PY'
import stat
import sys
from pathlib import Path

root = Path(sys.argv[1])
docs = [root / ".agents/skills" / name / "SKILL.md"
        for name in ("full-stop", "modernize", "perf-seat", "review", "takeover")]
runner = root / ".claude/skills/codex/scripts/codex-run"
for doc in [*docs, root / ".claude/skills/codex/SKILL.md", root / ".bashrc", root / ".zshenv", runner]:
    assert stat.S_IMODE(doc.stat().st_mode) == (0o700 if doc == runner else 0o600), doc
PY
then
  pass 'owner-only skills, launcher and shell files'
else
  err 'unexpected private file permissions'
fi

grep -Fxq 'existing local instructions' "$DEST/.gemini/GEMINI.md" || err 'Gemini lost local instructions'
for adapter in "$DEST/.gemini/GEMINI.md" "$DEST/.config/opencode/AGENTS.md" "$DEST/.copilot/copilot-instructions.md"; do
  [[ "$(grep -Fc '~/.agents/skills/kickoff/references/delegation.md' "$adapter")" == 1 ]] || err "routing missing or repeated: $adapter"
  [[ "$(grep -Fc 'Never merge a PR without my explicit confirmation' "$adapter")" == 1 ]] || err "merge consent missing or repeated: $adapter"
  [[ "$(grep -Fc 'git worktree list --porcelain' "$adapter")" == 1 ]] || err "workspace rule missing or repeated: $adapter"
done
check_primary_global_live_regressions

bash -n "$ROOT/scripts/check-agent-config-sync.sh" "$ROOT"/scripts/check/*.sh \
  "$ROOT/scripts/apply-guard.sh" "$ROOT/run_before_00-apply-guard.sh" \
  && pass 'bash -n' || err 'bash -n failed'
if [[ -f "$ROOT/dot_local/bin/executable_agent-config-sync" ]]; then
  bash -n "$ROOT/dot_local/bin/executable_agent-config-sync" && pass 'bash -n agent-config-sync' \
    || err 'bash -n agent-config-sync failed'
fi

echo
[[ "$fail" -eq 0 ]] && { echo "PASSED: agent-config-sync checks"; exit 0; }
echo "FAILED: agent-config-sync checks"; exit 1
