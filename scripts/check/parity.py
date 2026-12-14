"""Read-only inventory. Only output fixed labels, counts and states."""
import json
from pathlib import Path
import sys

import mcp_registry as mcp

ROOT = Path(sys.argv[1])
SPECS = json.loads((ROOT / "scripts/check/clients.json").read_text())
RULE = (ROOT / ".chezmoitemplates/agents-routing.md").read_text().strip()
CLIENTS, SERVICES = mcp.registry(ROOT)


def read(path):
    if not path:
        return ""
    try:
        return Path(path).expanduser().read_text()
    except (OSError, UnicodeError):
        return ""


def config(path):
    try:
        raw = read(path)
        if not raw or path.endswith(".yaml"):
            return None
        if path.endswith(".toml"):
            import tomllib
            return tomllib.loads(raw)
        return json.loads(raw)
    except (ImportError, ValueError):
        return None


def skills(client, manifest):
    spec = manifest.get("harnesses", {}).get(client)
    count = "?"
    if spec:
        root = Path(spec["skills_root"]).expanduser()
        names = [s for s, targets in manifest["skills"].items() if client in targets]
        count = f"{sum((root / s / 'SKILL.md').is_file() for s in names)}/{len(names)}"
    return count


def connections(client):
    spec = CLIENTS.get(client)
    unknown = ["?"] * len(mcp.CORE)
    if not spec:
        return unknown, "?"
    try:
        data = mcp.read_config(spec)
        settings = (config("~/.claude/settings.json") or {}) if client == "claude" else data
        plugins = settings.get("plugins", settings.get("enabledPlugins"))
        count = str(len(plugins)) if isinstance(plugins, dict) else "?"
        states = [mcp.state(client, spec, data, key, SERVICES[key], plugins or {}) for key in mcp.CORE]
        return states, count
    except FileNotFoundError:
        return ["absent"] * len(mcp.CORE), "?"
    except mcp.INVALID:
        return unknown, "?"


def has_capture(value):
    if isinstance(value, list):
        return any(map(has_capture, value))
    if not isinstance(value, dict):
        return False
    if "ai-memory" in str(value.get("command", "")):
        return True
    return any(map(has_capture, value.values()))


def capture_state(path):
    if not path:
        return "?"
    try:
        raw = Path(path).expanduser().read_text()
        if path.endswith(".ts"):
            return "set" if "ai-memory" in raw else "absent"
        data = json.loads(raw)
    except FileNotFoundError:
        return "absent"
    except (OSError, ValueError):
        return "?"
    if not isinstance(data, dict):
        return "?"
    hooks = data.get("hooks", data.get("ai-memory", {}))
    return "set" if has_capture(hooks) else "absent"


def inspect(client, files, manifest):
    rules, hook = files
    policy = {0: "missing", 1: "set"}.get(read(rules).count(RULE), "duplicate") if rules else "?"
    count = skills(client, manifest)
    cols, plugins = connections(client)
    capture = capture_state(hook)
    return [client, policy, count, *cols, capture, plugins]


if __name__ == "__main__":
    manifest = config("~/.agents/skill-targets.json") or {}
    print("Local files only. ? = unverified. Plugin count includes disabled entries.")
    print("Import checks the upstream file. Check running tools separately.")
    for row in [["client", "policy", "skills", "memory", "vault", "graph", "context7", "capture", "plugins"]]+[
        inspect(client, files, manifest) for client, files in SPECS.items()
    ]:
        print(" ".join(f"{v:<12}" for v in row).rstrip())
