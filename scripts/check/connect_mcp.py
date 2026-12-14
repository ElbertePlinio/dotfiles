"""Opt-in registration on this machine. Never transfer settings between profiles."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import mcp_registry as mcp

PROFILE_ENV = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}


def can_initialize(name, path):
    return (name in ("cursor", "antigravity") and path.parent.is_dir()
            and not path.exists() and not path.is_symlink())


def check_home(name, path):
    home = Path.home()
    mcp.require(path.resolve() == home.resolve() / path.relative_to(home))
    mcp.require(path.is_file() or can_initialize(name, path))
    if name not in PROFILE_ENV:
        return
    mcp.require(not os.environ.get(PROFILE_ENV[name]))
    if shutil.which("omarchy-agent-account-home"):
        home = subprocess.check_output(["omarchy-agent-account-home", name], stderr=subprocess.DEVNULL)
        mcp.require(not home.strip())


def additions(name, spec, data, services):
    missing = {}
    for key in spec.get("plugins", {}):
        if mcp.state(name, spec, data, key, services[key], {}) != "absent":
            sys.exit(f"{name}: {key} belongs to a plugin. Review the direct entry before connecting.")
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
    mcp.require(name == "antigravity")
    prefix = ["agy", "mcp", "add"]
    if "url" in server:
        return [*prefix, "-t", "http", key, server["url"]]
    return [*prefix, key, "--", server["command"], *server["args"]]


def updated(name, before, missing):
    # The Codex CLI starts OAuth on add. Cursor has no add command.
    data = mcp.parse(mcp.LOCAL[name], before.decode()) if before is not None else {}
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
    mcp.require(mcp.parse(mcp.LOCAL[name], text) == data)
    return text


def add_local(name, path, before, missing):
    text = updated(name, before, missing)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / path.name
        temp.write_bytes(text.encode())
        temp.chmod(0o600)
        check_home(name, path)
        if before is None:
            os.link(temp, path)  # Exclusive creation. Never replace a file that appeared mid-run.
        else:
            mcp.require(path.read_bytes() == before)
            temp.replace(path)


def plan(name, path, spec, services):
    check_home(name, path)
    before = path.read_bytes() if path.exists() else None
    data = mcp.parse(str(path), before.decode()) if before is not None else {}
    missing = additions(name, spec, data, services)
    if name in ("cursor", "codex") and missing:
        updated(name, before, missing)
    else:
        for key, server in missing.items():
            mcp.require(shutil.which(command(name, key, server)[0]))
    return before, missing


def apply(name, path, spec, services, before, missing):
    if name in ("cursor", "codex"):
        add_local(name, path, before, missing)
        print(f"{name}: added {', '.join(missing)}")
    else:
        for key, server in missing.items():
            check_home(name, path)
            mcp.require(before is None or path.is_file())
            pending = additions(name, spec, mcp.read_optional(spec), services)
            if key in pending:
                subprocess.run(command(name, key, server), check=True, cwd=Path.home(),
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=30)
                print(f"{name}: added {key}")
    mcp.require(not additions(name, spec, mcp.read_config(spec), services))


def available(name, path):
    if path.exists() or path.is_symlink():
        return True
    if not can_initialize(name, path):
        print(f"{name}: no local profile, skipped")
        return False
    if name == "antigravity" and not shutil.which("agy"):
        print("antigravity: no MCP file or agy CLI, skipped")
        return False
    return True


def connect(root):
    clients, services = mcp.registry(root)
    plans = {}
    for name, file in mcp.LOCAL.items():
        path = Path(file).expanduser()
        if not available(name, path):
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
