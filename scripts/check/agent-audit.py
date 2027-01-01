"""Count declared integration points. Never dump settings, events or runtime paths."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home()


def config(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
            return {}
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def commands(value):
    if isinstance(value, list):
        return sum(map(commands, value))
    if isinstance(value, dict):
        return int(isinstance(value.get("command"), str)) + sum(map(commands, value.values()))
    return 0


def count_hooks(path):
    data = config(path)
    hooks = data.get("hooks", data.get("ai-memory"))
    return commands(hooks) if isinstance(hooks, (dict, list)) else None


def skills():
    root = ROOT / "dot_agents/skills"
    docs = [*root.glob("*/SKILL.md"), *root.glob("*/private_SKILL.md")]
    descriptions = []
    manual = 0
    for doc in docs:
        header = doc.read_text().partition("---")[2].partition("---")[0]
        if re.search(r"(?m)^disable-model-invocation:\s*true\s*$", header):
            manual += 1
        else:
            match = re.search(r"(?m)^description:\s*(.*)$", header)
            if match:
                descriptions.append(match[1])
    return {"canonical": len(docs), "manual": manual,
            "descriptionBytes": sum(len(text.encode()) for text in descriptions),
            "installed": len(list((HOME / ".agents/skills").glob("*/SKILL.md")))}


def audit():
    pilot = config(HOME / ".local/state/kickoff-pilot/nightly.json")
    signals = ("resumed", "recovered", "escalations", "duplicate_events", "repair_replays", "overdue")
    totals = {k: pilot[k] for k in signals if type(pilot.get(k)) is int and pilot[k] >= 0}
    clients = config(ROOT / "scripts/check/clients.json")
    registry = config(ROOT / "dot_agents/mcp-targets.json")
    hooks = {name: count_hooks(Path(files[1]).expanduser()) for name, files in clients.items()
             if files[1] and files[1].endswith(".json")}
    return {"skills": skills(), "hookCommands": hooks, "sharedMcpServices": len(registry["services"]),
            "configuredClients": len(registry["clients"]), "lastPilotAudit": totals or None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="agent-config-sync audit", description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = audit()
    print(json.dumps(result, indent=None if args.json else 2))
