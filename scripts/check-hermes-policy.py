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
outputs = render([*hashes, hermes])
routing = (ROOT / ".chezmoitemplates/agents-routing.md").read_bytes()
workspace = (ROOT / ".chezmoitemplates/agents-shared-workspace-standards.md").read_bytes()
for path, expected in hashes.items():
    rendered = outputs[path]
    assert rendered.count(routing) == 1, path
    assert rendered.count(workspace) == 1, path
    assert hashlib.sha256(rendered).hexdigest() == expected, path + " changed semantics/bytes"
policy = outputs[hermes].decode()
assert policy.count(routing.decode()) == 1
assert policy.count(workspace.decode()) == 1
for part in ("prefix", "suffix"):
    text = (ROOT / (".chezmoitemplates/agents-shared-neutral-" + part + ".md")).read_text()
    assert policy.count(text) == 1
for forbidden in ("lanes_models", "pickforge-lanes models", "named profiles", "assessment attempts", "Task records survive", "Pi lanes", "SOUL.md"):
    assert forbidden not in policy, forbidden
for required in ("Never expose, commit, or send secrets", "publishing stay drafts", "explicitly request takes precedence for that role", "Execute small tasks directly", "native Hermes orchestration"):
    assert required in policy, required
# Optional integration test against the installed runtime's real config resolver.
if len(sys.argv) > 1:
    sys.path.insert(0, sys.argv[1])
    from hermes_cli.personality import resolve_ephemeral_system_prompt
    cfg = {"agent": {"system_prompt": policy}, "display": {"personality": "none"}}
    assert resolve_ephemeral_system_prompt(cfg) == policy.strip()
    cfg["display"]["personality"] = "concise"
    assert resolve_ephemeral_system_prompt(cfg) != policy.strip(), "personality must be checked before activation"
print("PASS: five existing harnesses match approved render hashes; Hermes shared routing; supported prompt resolver" if len(sys.argv) > 1 else "PASS: five existing harnesses match approved render hashes; Hermes shared routing")
