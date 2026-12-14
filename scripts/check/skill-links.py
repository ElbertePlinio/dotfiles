"""Validate the rendered portable skill registry in one process."""
import json
import os
from pathlib import Path
import sys


def problem(link, expected):
    if not link.is_symlink():
        return "not a symlink" if link.exists() else "missing"
    if os.readlink(link) != expected:
        return "wrong target"
    if not (link / "SKILL.md").is_file():
        return "broken"
    return None


def check(manifest, home):
    checked = failures = 0
    for skill, clients in manifest["skills"].items():
        for client in clients:
            spec = manifest["harnesses"][client]
            if spec["discovery"] == "canonical":
                continue
            root = home / spec["skills_root"].removeprefix("~/")
            link = root / skill
            checked += 1
            reason = problem(link, f"{spec['relative_prefix']}/{skill}")
            if reason:
                print(f"ERR {reason}: {link}", file=sys.stderr)
                failures += 1
    print(f"Portable skills: {checked} links, {failures} failures")
    return bool(failures)


if __name__ == "__main__":
    sys.exit(check(json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])))
