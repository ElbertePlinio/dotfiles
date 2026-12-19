#!/usr/bin/env python3
"""Disable only the exact Codex MCP entry installed by the old bootstrap."""
import os
from pathlib import Path
import stat
import sys
import tempfile
import tomllib


HEADER = b"[mcp_servers.pickforge-lanes]"
MANAGED = {"command": "pickforge-lanes-mcp", "args": ["--origin", "codex"]}


def configure():
    config = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"
    try:
        original = config.lstat()
    except FileNotFoundError:
        return 0
    if not stat.S_ISREG(original.st_mode) or original.st_nlink != 1 or original.st_uid != os.getuid():
        print("warning: preserved nonstandard Codex configuration", file=sys.stderr)
        return 0

    raw = config.read_bytes()
    data = tomllib.loads(raw.decode())
    entry = data.get("mcp_servers", {}).get("pickforge-lanes")
    # Extra keys (including an explicit enabled flag) belong to the user.
    if entry != MANAGED:
        if entry is not None and entry != {**MANAGED, "enabled": False}:
            print("warning: preserved custom Codex Lanes registration", file=sys.stderr)
        return 0

    # Insert one line. Preserve other settings, comments, whitespace and line endings.
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    marker = HEADER + newline
    if raw.count(marker) != 1:
        print("warning: preserved nonstandard Codex Lanes table", file=sys.stderr)
        return 0
    updated = raw.replace(marker, marker + b"enabled = false" + newline, 1)
    entry["enabled"] = False
    if tomllib.loads(updated.decode()) != data:
        raise ValueError("unexpected Codex configuration change")

    with tempfile.TemporaryDirectory(dir=config.parent) as directory:
        staged = Path(directory) / "config.toml"
        staged.write_bytes(updated)
        staged.chmod(0o600)
        current = config.lstat()
        if (not os.path.samestat(current, original) or current.st_ctime_ns != original.st_ctime_ns
                or config.read_bytes() != raw):
            raise ValueError("concurrent configuration update")
        os.replace(staged, config)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(configure())
    except (OSError, ValueError, AttributeError):
        print("error: cannot safely disable Codex Lanes, configuration preserved", file=sys.stderr)
        sys.exit(1)
