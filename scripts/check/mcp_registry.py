"""Validate local MCP declarations. Never emit config values or child output."""
import json
from pathlib import Path
import subprocess
import sys
import tomllib

TEMPLATES = {
    "pi": "dot_pi/agent/private_mcp.json.tmpl",
    "omp": "dot_omp/agent/mcp.json.tmpl",
    "grok": "dot_grok/config.toml.tmpl",
    "copilot": "private_dot_copilot/private_mcp-config.json.tmpl",
    "opencode": "dot_config/opencode/private_opencode.jsonc.tmpl",
    "vscode": "dot_config/private_Code/User/mcp.json.tmpl",
}
TABLES = {"grok": "mcp_servers", "codex": "mcp_servers", "opencode": "mcp", "vscode": "servers"}
CORE = ("ai-memory", "agentmemory-vault", "codegraph", "context7")
LOCAL = {"claude": "~/.claude.json", "codex": "~/.codex/config.toml",
         "antigravity": "~/.gemini/config/mcp_config.json", "cursor": "~/.cursor/mcp.json"}
INVALID = (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError)


def require(condition):
    if not condition:
        raise ValueError("invalid MCP configuration")


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


def parse(path, raw):
    data = tomllib.loads(raw) if path.endswith(".toml") else json.loads(raw, object_pairs_hook=unique)
    require(isinstance(data, dict))
    return data


def registry(root):
    data = parse("registry", (root / "dot_agents/mcp-targets.json").read_text())
    clients, servers = data["clients"], data["services"]
    require(data.keys() == {"version", "clients", "services"})
    require(data["version"] == 2 and set(servers) == set(CORE))
    require(set(clients) == TEMPLATES.keys() | LOCAL.keys())
    for name, spec in clients.items():
        validate_spec(name, spec)
    validate_services(servers)
    vault = servers["agentmemory-vault"]
    vault["args"] = [str(Path(vault["args"][0]).expanduser())]
    return clients, servers


def validate_services(servers):
    # These are public values. Keep headers, credentials and arbitrary commands out.
    for name, url in (("context7", "https://mcp.context7.com/mcp"),
                      ("ai-memory", "http://127.0.0.1:49374/mcp")):
        require(servers[name] == {"url": url})
    require(servers["codegraph"] == {"command": "codegraph", "args": ["serve", "--mcp"]})
    require(servers["agentmemory-vault"] == {
        "command": "python3", "args": ["~/AgentMemory/scripts/agent_memory_mcp.py"]})


def validate_spec(name, spec):
    groups = ("services", "plugins", "extensions")
    entries = [key for group in groups for key in spec.get(group, [])]
    require(sorted(entries) == sorted(CORE))
    require(spec.keys() <= {*groups, "alias", "mode", "path", "extra", "suppressed", "tools"})
    validate_routes(name, spec)
    validate_extras(spec)
    if name in LOCAL:
        require(spec["path"] == LOCAL[name])
        require(spec["mode"] == ("local" if name in ("cursor", "codex") else "cli"))
    else:
        require(spec["mode"] == ("toml" if name == "grok" else "template"))
    for key, value in spec.get("alias", {}).items():
        require(key in spec["services"] and value == key.replace("-", "_"))


def validate_extras(spec):
    for field in ("extra", "suppressed"):
        values = spec.get(field, [])
        require(isinstance(values, list) and all(isinstance(k, str) and k for k in values))
        require(len(values) == len(set(values)) and set(values).isdisjoint(CORE))


def validate_routes(name, spec):
    require(isinstance(spec["services"], list))
    routes = {
        "plugins": {"claude": {"context7": "context7@claude-plugins-official"}},
        "extensions": {"pi": {"ai-memory": "~/.pi/agent/extensions/ai-memory-pi.ts"}},
    }
    for kind, providers in routes.items():
        require(spec.get(kind, {}) == providers.get(name, {}))


def rendered(root, file):
    return subprocess.check_output(["chezmoi", "--source", str(root), "execute-template",
                                    "--file", str(root / file)], stderr=subprocess.DEVNULL, text=True)


def read_config(spec):
    path = spec["path"]
    return parse(path, Path(path).expanduser().read_text())


def read_optional(spec):
    try:
        return read_config(spec)
    except FileNotFoundError:
        return {}


def servers_for(name, data):
    servers = data.get(TABLES.get(name, "mcpServers"), {})
    require(isinstance(servers, dict))
    return servers


def enabled(data, key, server):
    return (key not in data.get("disabledServers", []) and server.get("enabled", True) is True
            and server.get("disabled", False) is False)


def matches(name, server, expected):
    if "url" in expected:
        field = "serverUrl" if name == "antigravity" else "url"
        if server.keys() & {"command", "url", "serverUrl"} != {field}:
            return False
        kind = "remote" if name == "opencode" else "http"
        return server[field] == expected["url"] and server.get("type", "http") == kind
    args = server.get("args", [])
    require(isinstance(args, list))
    if name == "cursor" and args[-2:] == ["--path", "${workspaceFolder}"]:
        args = args[:-2]
    command = server.get("command")
    if {"url", "serverUrl"} & server.keys():
        return False
    if name == "opencode":
        return server.get("type") == "local" and command == [expected["command"], *expected["args"]]
    kind = "local" if name == "copilot" else "stdio"
    return server.get("type", kind) == kind and command == expected["command"] and args == expected["args"]


def indirect(spec, key, plugins):
    if key in spec.get("plugins", {}):
        return "plugin" if plugins.get(spec["plugins"][key]) is True else "absent"
    if key in spec.get("extensions", {}):
        extension = Path(spec["extensions"][key]).expanduser()
        return "extension" if extension.is_file() and "tools/list" in extension.read_text() else "absent"
    raise ValueError("unknown provider")


def aliases_for(name, servers, key, expected):
    aliases = {key, key.replace("-", "_")}
    # The old vault alias also names an unrelated package in some profiles.
    if key == "agentmemory-vault" and "agentmemory" in servers:
        if matches(name, servers["agentmemory"], expected):
            aliases.add("agentmemory")
    return aliases


def state(name, spec, data, key, expected, plugins):
    servers = servers_for(name, data)
    target = spec.get("alias", {}).get(key, key)
    aliases = aliases_for(name, servers, key, expected)
    active = [k for k in aliases & servers.keys() if enabled(data, k, servers[k])]
    if key in data.get("disabledServers", []):
        return "disabled"
    if key not in spec["services"]:
        return "duplicate" if active else indirect(spec, key, plugins)
    if len(active) > 1:
        return "duplicate"
    if target not in active:
        if active:
            return "alias"
        return "disabled" if aliases & servers.keys() or target in data.get("disabledServers", []) else "absent"
    return "set" if matches(name, servers[target], expected) else "drift"


def validate_render(name, spec, data):
    servers = servers_for(name, data)
    require(set(servers) == set(spec["services"] + spec.get("extra", [])))
    require(sorted(data.get("disabledServers", [])) == sorted(spec.get("suppressed", [])))
    for key, tools in spec.get("tools", {}).items():
        require(tools and "*" not in tools and servers[key]["tools"] == tools)
    if name == "copilot":
        require(set(spec["tools"]) == set(servers))
    if name == "pi":
        require(all(servers[k].get("directTools") is True for k in spec["services"]))


def client_data(root, name, spec, live):
    if live:
        path = Path(spec["path"]).expanduser()
        if not path.exists() and not path.is_symlink():
            if name in ("pi", "vscode") and (path.parent / "settings.json").is_file():
                print(f"ERR: {name} profile lacks its managed MCP file")
                raise ValueError()
            print(f"SKIP: {name} has no user MCP file")
            return
        data = read_config(spec)
    elif name in TEMPLATES:
        data = parse(spec["path"], rendered(root, TEMPLATES[name]))
    else:
        return
    if not live or (name in TEMPLATES and name != "grok"):
        validate_render(name, spec, data)
    return data


def check_client(root, name, spec, services, live):
    data = client_data(root, name, spec, live)
    if data is None:
        return
    plugins = {}
    if name == "claude":
        plugins = read_optional({"path": "~/.claude/settings.json"}).get("enabledPlugins", {})
    failures = []
    for key in CORE:
        if not live and key in spec.get("extensions", {}):
            require("tools/list" in (root / "dot_pi/agent/extensions/ai-memory-pi.ts").read_text())
            continue
        result = state(name, spec, data, key, services[key], plugins)
        if result not in ("set", "extension", "plugin"):
            failures.append(f"{key} is {result}")
    if failures:
        print(f"ERR: {name} " + ", ".join(failures))
        raise ValueError()


def check(root, live, ignored=()):
    try:
        clients, services = registry(root)
    except INVALID:
        sys.exit("ERR: invalid MCP registry")
    failed = False
    for name, spec in clients.items():
        try:
            path = Path(spec["path"].removeprefix("~/"))
            if live and any(str(part) in ignored for part in (path, *path.parents)):
                print(f"SKIP: {name} MCP file is ignored locally")
                continue
            check_client(root, name, spec, services, live)
        except INVALID:
            print(f"ERR: {name} MCP configuration failed validation")
            failed = True
    if failed:
        sys.exit(1)
    print("PASS: MCP registry and client declarations")


if __name__ == "__main__":
    check(Path(sys.argv[1]), sys.argv[2] == "live", sys.stdin.read().splitlines() if "--ignored" in sys.argv else ())
