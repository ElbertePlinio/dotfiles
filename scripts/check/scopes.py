"""Plan and apply small, reversible sets of non-secret agent files."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home().resolve()
ARCHIVE = HOME / ".local/state/agent-config-sync/backups"
PROFILE = HOME / ".config/agent-config-sync/doctor.json"
SCOPES = {
    "routing": [".local/bin/agent-route"],
    "motion": [".local/bin/motion-frames", ".agents/motion-recordings.md"],
    "instructions": [".codex/AGENTS.md", ".claude/CLAUDE.md", ".grok/AGENTS.md", ".config/opencode/AGENTS.md",
                     ".agents/hermes-system-prompt.md", ".agents/skills/kickoff/references/delegation.md",
                     ".agents/shared/INDEX.md", ".agents/shared/coding-rules.md", ".agents/shared/browser-use.md",
                     ".agents/shared/desktop-capture.md", ".agents/shared/motion-recordings.md",
                     ".cursor/rules/shared.mdc"],
    "cli": [".local/bin/agent-config-sync"],
}
CLIENTS = {".codex/": "codex", ".claude/": "claude", ".grok/": "grok", ".config/opencode/": "opencode"}
SKILL = re.compile(r"skill:([a-z0-9][a-z0-9-]*)")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def run(*args):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True)
    check(result.returncode == 0, f"{Path(args[0]).name} failed. Check source and target access.")
    return result.stdout.decode()


def cz(*args):
    return run("chezmoi", "--source", str(ROOT), "--destination", str(HOME), *args)


def settings():
    file = PROFILE if PROFILE.is_file() else ROOT / "dot_config/agent-config-sync/doctor.json"
    config = json.loads(file.read_text())
    names = config["harnesses"]
    check(config["version"] == 1 and isinstance(names, list) and all(
        isinstance(n, str) and re.fullmatch("[a-z0-9-]+", n) for n in names), "Invalid local profile.")
    return names


def paths_for(scope, active):
    match = SKILL.fullmatch(scope)
    if match:
        return [f".agents/skills/{match[1]}/SKILL.md"]
    check(scope in SCOPES, "Choose routing, motion, instructions, cli or skill:NAME.")
    owner = lambda name: next((client for root, client in CLIENTS.items() if name.startswith(root)), None)
    return [name for name in SCOPES[scope] if owner(name) in [None, *active]]


def target(name):
    path = HOME / name
    check(path.is_relative_to(HOME) and ".." not in path.parts and path.parent.resolve() == path.parent,
          "Unsafe target parent. Manual reconciliation required.")
    check(not path.is_symlink() and (not path.exists() or path.is_file()), f"Unexpected type at {name}.")
    return path


def digest(contents, mode):
    return hashlib.sha256(str(mode).encode() + b"\0" + contents).hexdigest()


def fingerprint(path):
    if not path.exists():
        return None
    meta = path.stat()
    check(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, "Expected individual files.")
    return digest(path.read_bytes(), stat.S_IMODE(meta.st_mode))


def expected(names):
    data = json.loads(cz("dump", "--format=json", "--", *(str(target(n)) for n in names)))
    check(set(data) == set(names), "Unexpected plan targets.")
    output = {}
    for name, item in data.items():
        check(item["type"] == "file" and item["perm"] in (0o600, 0o640, 0o644, 0o700, 0o750, 0o755),
              "Unexpected target permissions.")
        output[name] = digest(item.get("contents", "").encode(), item["perm"])
    return output


def snapshot(scopes):
    active = settings()
    names = sorted({name for s in scopes for name in paths_for(s, active)})
    managed = set(cz("managed", "--include=files", "--path-style=relative").splitlines())
    selected = [name for name in names if name in managed]
    desired = expected(selected) if selected else {}
    actual = {name: fingerprint(target(name)) for name in selected}
    changes = {name: "create" if actual[name] is None else "update"
               for name in selected if actual[name] != desired[name]}
    skipped = sorted(set(names) - managed)
    key = json.dumps([str(HOME), str(ROOT), active, scopes, desired, actual, skipped], sort_keys=True)
    summary = {"profile": active, "checked": len(selected), "changes": changes,
               "unmanaged": skipped, "plan": hashlib.sha256(key.encode()).hexdigest()}
    return summary, actual, desired


def guard(names):
    env = dict(os.environ, CHEZMOI_SOURCE_DIR=str(ROOT), CHEZMOI_DEST_DIR=str(HOME))
    for key in ("CHEZMOI_ARGS", "CHEZMOI_CONFIG_FILE", "CHEZMOI_EXECUTABLE"):
        env.pop(key, None)
    result = subprocess.run(["bash", str(ROOT / "scripts/apply-guard.sh"),
                             *(str(target(n)) for n in names)], env=env, capture_output=True)
    return result.returncode == 0


def report(scopes):
    info, before, after = snapshot(scopes)
    changes = info["changes"]
    info["blocked"] = bool(info["unmanaged"] or (changes and not guard(changes)))
    return info, before, after


def archive_root():
    check(ARCHIVE.resolve() == ARCHIVE, "Unsafe backup location.")
    ARCHIVE.mkdir(parents=True, exist_ok=True, mode=0o700)
    check(ARCHIVE.stat().st_mode & 0o077 == 0, "Backup folder must be private.")
    return ARCHIVE


def backup(scope, changes, before, after):
    mask = os.umask(0o077)
    try:
        return save_files(scope, changes, before, after)
    finally:
        os.umask(mask)


def save_files(scope, changes, before, after):
    folder = Path(tempfile.mkdtemp(dir=archive_root(), prefix="change-"))
    records = {}
    for n in changes:
        path = target(n)
        check(fingerprint(path) == before[n], "Local file changed during backup.")
        if before[n] is not None:
            stored = folder / n
            stored.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, stored, follow_symlinks=False)
            check(fingerprint(stored) == before[n], "Backup verification failed.")
        records[n] = [before[n], after[n]]
    (folder / "record.json").write_text(json.dumps({"scope": scope, "files": records}))
    return folder.name


def recoverable(files, folder, automatic):
    todo = []
    conflicts = []
    for name, (old, new) in files.items():
        try:
            current = fingerprint(target(name))
        except (OSError, ValueError):
            if not automatic:
                raise
            conflicts.append(name)
            continue
        if current == old:
            continue
        if current != new:
            conflicts.append(name)
            continue
        stored = folder / name
        check(stored.resolve() == stored and fingerprint(stored) == old, "Invalid backup.")
        todo.append(name)
    check(automatic or not conflicts, "Preserved later edits. No files restored.")
    return todo, conflicts


def restore(key, *, automatic=False):
    check(re.fullmatch("change-[a-z0-9_]+", key), "Invalid backup ID.")
    folder = archive_root() / key
    check(not folder.is_symlink(), "Unsafe backup location.")
    record = json.loads((folder / "record.json").read_text())
    files = record["files"]
    check(set(files) <= set(paths_for(record["scope"], list(CLIENTS.values()))), "Invalid backup scope.")
    todo, conflicts = recoverable(files, folder, automatic)
    for name in todo:
        old, new = files[name]
        path = target(name)
        check(fingerprint(path) == new, f"Preserved later edits to {name}.")
        if old is None:
            path.unlink()
        else:
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                saved = shutil.copy2(folder / name, Path(tmp) / "restore")
                check(fingerprint(saved) == old and fingerprint(target(name)) == new, "Files changed.")
                os.replace(saved, path)
        check(fingerprint(path) == old, "Recovery verification failed.")
    check(not conflicts, "Preserved later edits. Restored other matching files.")
    return {"restored": todo}


def apply(scope, plan):
    info, before, after = report([scope])
    check(info["plan"] == plan, "Stale plan. Review a new preview.")
    check(not info["blocked"], "Scope blocked. Check for local edits or ignored targets.")
    changes = info["changes"]
    if not changes:
        return {"applied": []}
    run("bash", str(ROOT / "scripts/check-agent-config-sync.sh"))
    check(report([scope])[0] == info, "Plan changed during validation.")
    key = backup(scope, changes, before, after)
    print(f"Recovery: agent-config-sync restore {key}", file=sys.stderr, flush=True)
    try:
        check(snapshot([scope])[0]["plan"] == plan, "Plan changed during backup.")
        for name in changes:
            target(name).parent.mkdir(parents=True, exist_ok=True)
        args = [str(target(n)) for n in changes]
        cz("apply", "--no-tty", "--", *args)
        check(all(fingerprint(target(n)) == after[n] for n in changes), "Unexpected application result.")
        cz("verify", "--exclude=scripts", "--", *args)
    except (Exception, KeyboardInterrupt):
        try:
            restore(key, automatic=True)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError):
            print(f"Automatic recovery incomplete. Inspect backup {key}.", file=sys.stderr)
        raise
    return {"applied": list(changes), "backup": key}


def arguments():
    parser = argparse.ArgumentParser(prog="agent-config-sync")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "plan", "apply"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--scope", required=name != "status")
        cmd.add_argument("--json", action="store_true")
        if name == "apply":
            cmd.add_argument("--plan", required=True)
    commands.add_parser("restore").add_argument("backup")
    return parser.parse_args()


def main():
    args = arguments()
    if args.action == "restore":
        result = restore(args.backup)
        if result["restored"]:
            print("Review the source or run chezmoi merge before the next apply. "
                  "Restored files can appear as local edits.", file=sys.stderr)
    elif args.action == "apply":
        result = apply(args.scope, args.plan)
    else:
        result = report([args.scope] if args.scope else sorted(SCOPES))[0]
    display(result, getattr(args, "json", False))
    return 2 if result.get("blocked") else 0


def display(result, as_json):
    if as_json:
        print(json.dumps(result, separators=(",", ":")))
    else:
        for k, v in result.items():
            if v or k in ("checked", "blocked", "applied", "restored"):
                print(k, json.dumps(v) if not isinstance(v, str) else v)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as exc:
        sys.exit(f"agent-config-sync: {exc}" if type(exc) is ValueError else "agent-config-sync: scope check failed.")
