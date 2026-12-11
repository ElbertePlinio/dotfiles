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


def remove_extra_link(root: Path, link_file: Path, check_only: bool) -> int:
    if not link_file.exists():
        return 0
    rel = link_file.relative_to(root)
    if check_only:
        print(f"EXTRA   {rel}")
    else:
        link_file.unlink()
        print(f"REMOVED {rel}")
    return 1


def ensure_expected_link(
    root: Path, link_file: Path, expected: str, check_only: bool
) -> int:
    current = link_file.read_text() if link_file.exists() else None
    if current == expected:
        return 0
    rel = link_file.relative_to(root)
    if check_only:
        print(f"DRIFT   {rel}")
    else:
        link_file.parent.mkdir(parents=True, exist_ok=True)
        link_file.write_text(expected)
        print(f"LINKED  {rel}")
    return 1


def sync_skill_links(root: Path, manifest: dict, check_only: bool) -> int:
    canonical_root = root / manifest["canonical_source"]
    harnesses = manifest["harnesses"]
    symlink_harnesses = [
        (name, meta)
        for name, meta in sorted(harnesses.items())
        if meta["discovery"] == "symlink"
    ]
    skills = sorted(p.parent.name for p in canonical_root.glob("*/SKILL.md"))

    changed = 0
    all_names = set(harnesses.keys())
    for skill in skills:
        allowed = HARNESS_SCOPED_SKILLS.get(skill, all_names)
        for harness, meta in symlink_harnesses:
            link_file = root / meta["source_root"] / f"symlink_{skill}"
            if harness not in allowed:
                changed += remove_extra_link(root, link_file, check_only)
            else:
                expected = f"{meta['relative_prefix']}/{skill}\n"
                changed += ensure_expected_link(root, link_file, expected, check_only)
    return changed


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
    changed = sync_skill_links(root, manifest, args.check)
    if args.check and changed:
        return 1
    if not changed:
        print("All portable skill symlinks are in sync.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
