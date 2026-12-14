"""Read-only inventory. Only output fixed labels, counts and states."""
import json
from pathlib import Path
import sys

ROOT = Path(sys.argv[1])
SPECS = json.loads((ROOT / "scripts/check/clients.json").read_text())
RULE = (ROOT / ".chezmoitemplates/agents-routing.md").read_text().strip()
SERVICES = (("ai-memory", "ai_memory"), ("agentmemory-vault", "agentmemory_vault", "agentmemory"), ("codegraph",))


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


def service(servers, names):
    matches = [servers[k] for k in names if k in servers]
    active = [m for m in matches if isinstance(m, dict) and m.get("enabled", True) and not m.get("disabled")]
    if len(active) > 1:
        return "duplicate"
    return "set" if active else "absent"


def skills(client, manifest):
    spec = manifest.get("harnesses", {}).get(client)
    count = "?"
    if spec:
        root = Path(spec["skills_root"]).expanduser()
        names = [s for s, targets in manifest["skills"].items() if client in targets]
        count = f"{sum((root / s / 'SKILL.md').is_file() for s in names)}/{len(names)}"
    return count


def connections(mcp):
    data = config(mcp)
    cols = ["?"] * 3
    plugins = "?"
    if isinstance(data, dict):
        servers = data.get("mcp_servers", data.get("mcpServers", data.get("mcp")))
        if isinstance(servers, dict):
            cols = [service(servers, names) for names in SERVICES]
        enabled = data.get("plugins", data.get("enabledPlugins"))
        if isinstance(enabled, dict):
            plugins = str(len(enabled))
    return cols, plugins


def inspect(client, files, manifest):
    rules, mcp, hook = files
    policy = {0: "missing", 1: "set"}.get(read(rules).count(RULE), "duplicate") if rules else "?"
    count = skills(client, manifest)
    cols, plugins = connections(mcp)
    capture = ("set" if "ai-memory" in read(hook) else "absent") if hook else "?"
    return [client, policy, count, *cols, capture, plugins]


if __name__ == "__main__":
    manifest = config("~/.agents/skill-targets.json") or {}
    print("Local files only. ? = unverified. Plugin count includes disabled entries.")
    print("Native extensions, inherited tools and running processes need a separate check.")
    for row in [["client", "policy", "skills", "memory", "vault", "graph", "capture", "plugins"]]+[
        inspect(client, files, manifest) for client, files in SPECS.items()
    ]:
        print(" ".join(f"{v:<12}" for v in row).rstrip())
