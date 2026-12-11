#!/usr/bin/env python3
"""Ensure every universal portable skill in dot_agents/skills has a symlink source in every symlink harness."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

HARNESS_SCOPED_SKILLS = {
    "kickoff-codex": {"codex"},
}


def load_manifest(root: Path) -> dict:
    raw = subprocess.check_output(
        [
            "chezmoi",
            "--source",
            str(root),
            "execute-template",
            "--file",
            str(root / "dot_agents/skill-targets.json.tmpl"),
        ],
        text=True,
    )
    return json.loads(raw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report missing or mismatched symlink sources without modifying files.",
    )
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    manifest = load_manifest(root)
    canonical_root = root / manifest["canonical_source"]
    harnesses = manifest["harnesses"]
    skills = sorted(p.parent.name for p in canonical_root.glob("*/SKILL.md"))

    changed = 0
    for skill in skills:
        allowed = HARNESS_SCOPED_SKILLS.get(skill, set(harnesses.keys()))
        for harness, meta in sorted(harnesses.items()):
            if meta["discovery"] != "symlink":
                continue
            src_dir = root / meta["source_root"]
            link_file = src_dir / f"symlink_{skill}"
            expected = f"{meta['relative_prefix']}/{skill}\n"
            if harness not in allowed:
                if link_file.exists():
                    changed += 1
                    if args.check:
                        print(f"EXTRA   {link_file.relative_to(root)}")
                    else:
                        link_file.unlink()
                        print(f"REMOVED {link_file.relative_to(root)}")
                continue
            current = link_file.read_text() if link_file.exists() else None
            if current != expected:
                changed += 1
                if args.check:
                    print(f"DRIFT   {link_file.relative_to(root)}")
                else:
                    src_dir.mkdir(parents=True, exist_ok=True)
                    link_file.write_text(expected)
                    print(f"LINKED  {link_file.relative_to(root)}")

    if args.check and changed:
        return 1
    if not changed:
        print("All portable skill symlinks are in sync.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
