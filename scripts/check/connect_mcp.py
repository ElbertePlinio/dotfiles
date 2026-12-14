"""Opt-in registration on this machine. Never transfer settings between profiles."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import mcp_registry as mcp

PROFILE_ENV = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME", "grok": "GROK_HOME"}
PROVIDERS = {**mcp.LOCAL, "grok": "~/.grok/config.toml"}


def check_home(name, path):
    mcp.require(path.is_file() and path.resolve() == path)
    if name not in PROFILE_ENV:
        return
    mcp.require(not os.environ.get(PROFILE_ENV[name]))
    if shutil.which("omarchy-agent-account-home"):
        home = subprocess.check_output(["omarchy-agent-account-home", name], stderr=subprocess.DEVNULL)
        mcp.require(not home.strip())


def additions(name, spec, data, services):
    missing = {}
    for key in spec["services"]:
        result = mcp.state(name, spec, data, key, services[key], {})
        if result == "absent":
            missing[spec.get("alias", {}).get(key, key)] = services[key]
        elif result != "set":
            sys.exit(f"{name}: {key} is {result}. Review the existing entry before connecting.")
    return missing


def command(name, key, server):
    if name == "claude":
        kind = "http" if "url" in server else "stdio"
        return ["claude", "mcp", "add-json", "--scope", "user", key, json.dumps(dict(server, type=kind))]
    prefix = {"grok": ["grok", "mcp", "add", "--scope", "user"],
              "antigravity": ["agy", "mcp", "add"]}[name]
    if "url" in server:
        return [*prefix, "-t", "http", key, server["url"]]
    return [*prefix, key, "--", server["command"], *server["args"]]


def updated(name, before, missing):
    # The Codex CLI starts OAuth on add. Cursor has no add command.
    data = mcp.parse(PROVIDERS[name], before.decode())
    table = mcp.TABLES.get(name, "mcpServers")
    data.setdefault(table, {}).update(missing)
    if name == "codex":
        text = before.decode()
        for key, server in missing.items():
            text += f"\n[mcp_servers.{key}]\n"
            for field, value in server.items():
                text += f"{field} = {json.dumps(value, ensure_ascii=False)}\n"
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    mcp.require(mcp.parse(PROVIDERS[name], text) == data)
    return text


def add_local(name, path, before, missing):
    text = updated(name, before, missing)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / path.name
        temp.write_bytes(text.encode())
        temp.chmod(0o600)
        check_home(name, path)
        mcp.require(path.read_bytes() == before)
        temp.replace(path)


def plan(name, path, spec, services):
    check_home(name, path)
    before = path.read_bytes()
    missing = additions(name, spec, mcp.parse(str(path), before.decode()), services)
    if name in ("cursor", "codex") and missing:
        updated(name, before, missing)
    else:
        for key, server in missing.items():
            mcp.require(shutil.which(command(name, key, server)[0]))
    return before, missing


def apply(name, path, spec, services, before, missing):
    if name in ("cursor", "codex"):
        add_local(name, path, before, missing)
    else:
        for key, server in missing.items():
            check_home(name, path)
            pending = additions(name, spec, mcp.read_config(spec), services)
            if key in pending:
                subprocess.run(command(name, key, server), check=True, cwd=Path.home(),
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=30)
    mcp.require(not additions(name, spec, mcp.read_config(spec), services))
    print(f"{name}: verified {len(missing)} added services")


def connect(root):
    clients, services = mcp.registry(root)
    plans = {}
    for name, file in PROVIDERS.items():
        path = Path(file).expanduser()
        if not path.exists() and not path.is_symlink():
            print(f"{name}: no local profile, skipped")
            continue
        try:
            mcp.require(clients[name]["path"] == file)
            before, missing = plan(name, path, clients[name], services)
            if missing:
                plans[name] = (path, clients[name], services, before, missing)
        except mcp.INVALID:
            sys.exit(f"{name}: check the default profile, its config and CLI. Nothing written.")
    for name, args in plans.items():
        try:
            apply(name, *args)
        except mcp.INVALID:
            sys.exit(f"{name}: registration stopped. Check parity before retrying.")
    if not plans:
        print("No additions needed for existing profiles.")


if __name__ == "__main__":
    try:
        connect(Path(sys.argv[1]))
    except mcp.INVALID:
        sys.exit("Cannot validate the MCP registry.")
