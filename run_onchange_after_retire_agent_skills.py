#!/usr/bin/env python3
"""Archive exact older bundles after installation. Leave local variants alone."""
import hashlib
import os
import sys
import tempfile
from pathlib import Path

VERSIONS = [
    [
        "motion-reference",
        {
            "SKILL.md": "86d458d43a889f5ce33dcd76e4a8771534f6bf286e9492cff5e9f11fb0e96408",
            "scripts/motion_frames.py": "624ec6035d9be3886fa9df96ea654d52b2ae1489b2c03e34605a5be91bc72558"
        }
    ],
    [
        "report-page",
        {
            "SKILL.md": "2bc5fe763e8a18ca9d3045784cbaa7c80d26a53c86ad6316a6c72b5844b14483",
            "references/schema.md": "238004745923d983cf7958972c593b18c901fd6025fb1a79e4d730fd29c764fc",
            "scripts/render.py": "9fe6931b163364d647c189e0a4407371cc30f6ed2785f757f60c5e4b2b1a0f9c"
        }
    ],
    [
        "motion-reference",
        {
            "SKILL.md": "76a00d03ca655c5969199bdb13224eb5ca5656b433802f39f634099ac5b247fa",
            "scripts/motion_frames.py": "6ce862296cdd4d439e54c0798f887afd6584de41527333d3707776315168d8e4",
            "references/recordings.md": "c34287af65a5fc7788b30eee60dd716de10da5d25e0e0f1016a3ba8c2eed54e3"
        }
    ]
]
CLIENTS = (".claude", ".cursor", ".gemini/config", ".grok", ".hermes", ".omp/agent",
           ".pi/agent", ".copilot", ".hermes-next")


def known(directory, files):
    if directory.is_symlink() or directory.resolve() != directory:
        return False
    paths = list(directory.rglob("*"))
    if any(p.is_symlink() for p in paths):
        return False
    names = {str(p.relative_to(directory)) for p in paths if not p.is_dir()}
    if names != set(files):
        return False
    return all(p.is_file() and p.stat().st_size < 1024 * 1024
               and hashlib.sha256(p.read_bytes()).hexdigest() == files[name]
               for name in names for p in [directory / name])


def archive(home, name):
    directory = home / ".agents/skills" / name
    if name == "motion-reference" and not all((home / rel).is_file() for rel in
            (".local/bin/motion-frames", ".agents/motion-recordings.md")):
        return
    versions = [files for skill, files in VERSIONS if name == skill]
    if os.path.lexists(directory) and not any(known(directory, files) for files in versions):
        print(f"Preserved custom {name}. Review locally.", file=sys.stderr)
        return
    links = [home / root / "skills" / name for root in CLIENTS]
    entries = [p for p in links if p.is_symlink() and p.parent.resolve() == p.parent
               and Path(os.path.normpath(p.parent / os.readlink(p))) == directory]
    if directory.exists():
        entries.append(directory)
    if not entries:
        return
    preserve(home, name, entries)


def preserve(home, name, entries):
    root = home / ".local/state/agent-config-backups"
    if root.resolve() != root:
        raise SystemExit("Unexpected backup location")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup = Path(tempfile.mkdtemp(prefix=name + "-", dir=root))
    print(f"Archiving {name} in {backup}", flush=True)
    for path in entries:
        destination = backup / path.relative_to(home)
        destination.parent.mkdir(parents=True, exist_ok=True)
        path.rename(destination)


if __name__ == "__main__":
    os.umask(0o077)
    home = Path(os.environ.get("CHEZMOI_DEST_DIR", Path.home())).resolve()
    for skill in ("report-page", "motion-reference"):
        archive(home, skill)
