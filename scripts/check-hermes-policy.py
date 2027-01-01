#!/usr/bin/env python3
"""Source-only Hermes adapter contract; never reads live configuration."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def render(paths):
    # One invocation for all text templates. NUL preserves whitespace at both ends.
    source = b"\0".join((ROOT / path).read_bytes() for path in paths)
    output = subprocess.check_output(
        ["chezmoi", "--source", str(ROOT), "execute-template"], input=source
    )
    return dict(zip(paths, output.split(b"\0"), strict=True))


hashes = json.loads((ROOT / "scripts/check/hermes-policy-render-hashes.json").read_text())
hermes = "dot_agents/hermes-system-prompt.md.tmpl"
cursor = "dot_cursor/rules/shared.mdc.tmpl"
coding = "dot_agents/shared/coding-rules.md.tmpl"
index = "dot_agents/shared/INDEX.md.tmpl"
guides = {f"dot_agents/shared/{name}.md.tmpl": ROOT / f"dot_agents/{name}.md"
          for name in ("browser-use", "desktop-capture", "motion-recordings")}
outputs = render([*hashes, hermes, cursor, coding, index, *guides])
common = (ROOT / ".chezmoitemplates/agents-common.md").read_bytes().strip()
routing = (ROOT / ".chezmoitemplates/agents-routing.md").read_bytes()
workspace = (ROOT / ".chezmoitemplates/agents-shared-workspace-standards.md").read_bytes()
for path in [*hashes, coding]:
    rendered = outputs[path]
    for part in (common, routing, workspace):
        assert rendered.count(part) == 1, path
for path, expected in hashes.items():
    assert hashlib.sha256(outputs[path]).hexdigest() == expected, path + " changed semantics/bytes"
# Grok and OMP also read Cursor rules, so the full policy there would reach them twice.
assert outputs[cursor].count(common) == 1 and routing not in outputs[cursor]
assert b"~/.agents/shared/coding-rules.md" in outputs[cursor]
# Bots get the common rules. The coding rules stay one skill_view away.
policy = outputs[hermes].decode()
assert policy.encode().count(common) == 1
assert policy.count("Never merge a PR without my explicit confirmation in this conversation.") == 1
assert routing.decode() not in policy and workspace.decode() not in policy
assert len(policy) <= 2500, "Hermes accepts 4000 characters per plugin section and 8000 in total"
for required in ("Never expose, commit, or send secrets", "for GitHub in English", "approval card", "Execute small tasks directly"):
    assert required in policy, required
for path, source in guides.items():
    assert outputs[path] == source.read_bytes(), path + " is not its source"
listing = outputs[index].decode()
for path in [coding, *guides]:
    assert f"`{Path(path).name.removesuffix('.tmpl')}`" in listing, path
for link in (ROOT / "dot_hermes/skills").glob("symlink_*"):
    assert f"- `{link.name.removeprefix('symlink_')}`: " in listing, link.name
# Optional integration test against the installed runtime's real config resolver.
if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])
    from hermes_cli.personality import resolve_ephemeral_system_prompt
    cfg = {"agent": {"system_prompt": policy}, "display": {"personality": "none"}}
    assert resolve_ephemeral_system_prompt(cfg) == policy.strip()
    cfg["display"]["personality"] = "concise"
    assert resolve_ephemeral_system_prompt(cfg) != policy.strip(), "personality must be checked before activation"
print("PASS: five harnesses match approved render hashes; Hermes, Cursor and shared guides derive from one source; supported prompt resolver" if len(sys.argv) > 1 else "PASS: five harnesses match approved render hashes; Hermes, Cursor and shared guides derive from one source")
