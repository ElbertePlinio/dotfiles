"""Local budget for the T3 pilot. No network, messages, Git writes, credentials or raw thread data."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import re
import subprocess
import time
import sys
from datetime import datetime, timezone

ROOT = Path.home() / ".local/state/kickoff-pilot"
DAY = 86400
WINDOW = 3 * DAY
DELAY = 45 * 60
LIMITS = {"arm": 6, "wake": 2, "brontes": 1}


def key(value):
    return hashlib.sha256(value.encode()).hexdigest()


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def identity():
    thread = os.environ.get("T3CODE_THREAD_ID")
    if not thread:
        raise ValueError("missing T3 thread")
    common = Path(subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        text=True, stderr=subprocess.DEVNULL, timeout=5).strip()).resolve()
    if not any(common.is_relative_to(Path.home() / "Projects" / root)
               for root in ("Personal", "Pickforge")):
        raise ValueError("outside pilot repositories")
    return key(thread), key(str(common))


def summary(state, now):
    rows = list(state["threads"].values())
    counts = {k: sum(r["state"] == k for r in rows) for k in
              ("armed", "claimed", "repair", "waiting", "complete", "paused", "input", "failed")}
    return {"active": state["start"] <= now < state["end"], "expires": stamp(state["end"]),
            "counts": counts, "wakes_reserved": sum("wake" in r for r in rows),
            "resumed": sum("resumed" in r for r in rows),
            "recovered": sum("resumed" in r and r["state"] == "complete" for r in rows),
            "critical_claims": len(state["issues"]),
            "escalations": sum(r.get("escalated", False) for r in rows),
            "duplicate_events": sum(r.get("duplicates", 0) for r in rows),
            "repair_replays": sum(r.get("replayed", False) and not r.get("aborted") for r in rows),
            "stalled": sum(r["state"] == "claimed" and now >= r["resumed"] + 2 * DELAY for r in rows),
            "overdue": sum(r["state"] == "armed" and now >= r["start"] + 2 * DELAY for r in rows)}


def verify(snapshot, action):
    # Only booleans and status codes. The lead checks current evidence via native tools.
    common = {"owner": True, "authorized": True, "main": True, "budget": True,
              "pinned": False, "settled": False, "snoozed": False, "pending": False,
              "paused": False, "watching": False, "queued": False, "other_wake": False}
    if action == "abort":
        common = {"owner": True, "main": True, "launch_refused": True, "no_thread": True}
    if action == "resume":
        common.update(system_wake=True, same_request=True, prior_completed=True, missing_proof=True)
    if action == "brontes":
        common.update(automated=False, prior_wait_resolved=True, critical=True, reproduced=True, independent=True, deduped=True, repair_child=False)
    if not isinstance(snapshot, dict) or any(snapshot.get(k) is not v for k, v in common.items()):
        raise ValueError("missing evidence or unsafe state")


def reserve(state, kind, now):
    stamps = state["budget"][kind]
    if sum(t > now - DAY for t in stamps) >= LIMITS[kind]:
        raise ValueError("rolling 24h limit")
    stamps.append(now)


def failure(row, arg):
    if not re.fullmatch(r"[a-z0-9_-]{1,48}:[a-zA-Z0-9_-]{1,80}", arg):
        raise ValueError("expected cause:attempt")
    cause, attempt = map(key, arg.split(":"))
    seen = row.setdefault("attempts", {})
    if attempt in seen:
        row["duplicates"] = row.get("duplicates", 0) + 1
        return {"decision": "ignore"}
    if row.get("escalated"):
        return {"decision": "escalated"}
    seen[attempt] = cause
    if list(seen.values()).count(cause) >= 2 or len(seen) >= 3:
        row.update(escalated=True, state="input")
        return {"decision": "escalate"}
    return {"decision": "change-approach"}


def operator(state, action, now):
    if action == "init":
        if state:
            raise ValueError("pilot already initialized")
        state.update(start=now, end=now + WINDOW, threads={}, issues={}, budget={k: [] for k in LIMITS})
    if not state:
        raise ValueError("pilot off")
    if action == "disable":
        state["end"] = min(now, state["end"])
    result = summary(state, now)
    if action == "audit":
        topics = {"overdue": "verify the lost wake and check the expiry window",
                  "stalled": "check the claimed delivery and its current proof without starting another wake",
                  "escalations": "review failed approaches before changing the retry cap",
                  "duplicate_events": "inspect the repeated event source"}
        result["review"] = [note for field, note in topics.items() if result[field]]
    return result


def arm(state, now, thread, repo):
    rows = state["threads"]
    if thread in rows or not state["start"] <= now < state["end"] - 2 * DELAY:
        raise ValueError("already registered or outside pilot")
    if sum(r["state"] == "armed" and now < r["start"] + 2 * DELAY for r in rows.values()) >= 3:
        raise ValueError("three outstanding checks")
    if sum(t > now - DAY for t in state["budget"]["wake"]) >= LIMITS["wake"]:
        raise ValueError("recovery budget spent")
    reserve(state, "arm", now)
    nonce = secrets.token_hex(12)
    rows[thread] = dict(repo=repo, state="armed", start=now, wake=nonce)
    return {"clientRequestId": "delivery-" + nonce, "nonce": nonce, "runAt": stamp(now + DELAY)}


def issue_key(arg):
    if not arg.isascii() or not arg.isdecimal() or not 0 < int(arg) < 10**10:
        raise ValueError("expected canonical Brontes issue number")
    return key(str(int(arg)))


def repair(state, row, thread, arg, now):
    issue = issue_key(arg)
    if issue in state["issues"] or "incident" in row or row.get("aborted"):
        raise ValueError("already claimed")
    reserve(state, "brontes", now)
    state["issues"][issue] = now
    state["threads"][thread] = row
    row.update(incident=issue, state="repair")
    return {"clientRequestId": "brontes-" + issue[:24]}


def resume(state, row, arg, now):
    if row["state"] != "armed" or row["wake"] != arg or not DELAY - 60 <= now - row["start"] < 2 * DELAY:
        raise ValueError("early, late, stale or duplicate wake")
    reserve(state, "wake", now)
    row.update(state="claimed", resumed=now)
    return {"claimed": True}


def change(state, action, now, thread="", repo="", arg=""):
    if action in ("init", "status", "disable", "audit"):
        return operator(state, action, now)
    if not state:
        raise ValueError("pilot off")
    if action == "arm":
        return arm(state, now, thread, repo)
    row = state["threads"].get(thread)
    if action == "brontes" and row is None and state["start"] <= now < state["end"]:
        row = dict(repo=repo, state="repair", start=now)
    if not row or row["repo"] != repo:
        raise ValueError("no registration for this thread and repository")
    if action in ("resume", "brontes"):
        if not row["start"] <= now < state["end"] or row["state"] not in ("armed", "claimed", "repair", "waiting", "input") or row.get("escalated"):
            raise ValueError("not active")
        if action == "resume":
            return resume(state, row, arg, now)
        return repair(state, row, thread, arg, now)
    return record(row, action, arg)


def record(row, action, arg):
    if row["state"] in ("complete", "paused", "failed"):
        raise ValueError("closed")
    if action == "failure":
        return failure(row, arg)
    if action == "abort":
        if row.get("aborted") or row.get("replayed") or issue_key(arg) != row.get("incident"):
            raise ValueError("no matching launch")
        row["aborted"] = True
        return {"aborted": True}
    if action == "replayed":
        if "incident" not in row or row.get("replayed"):
            raise ValueError("no repair pending")
        row["replayed"] = True
        return {"replayed": True}
    if action not in {"waiting", "input", "paused", "failed", "complete"}:
        raise ValueError("unknown action")
    if action == "complete" and "incident" in row and not row.get("replayed"):
        raise ValueError("repeat the original journey first")
    row["state"] = action
    return {"state": action}


def write(file, data):
    tmp = file.with_suffix(".tmp")
    with tmp.open("w") as out:
        json.dump(data, out, sort_keys=True)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, file)
    directory = os.open(file.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices="init status audit disable arm resume brontes abort failure replayed waiting input paused failed complete".split())
    parser.add_argument("argument", nargs="?", default="")
    args = parser.parse_args()
    os.umask(0o077)
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = ROOT / "state.json"
    ids = ("", "") if args.action in ("init", "disable", "status", "audit") else identity()
    if args.action in ("arm", "resume", "brontes", "abort"):
        if sys.stdin.isatty():
            raise ValueError("expected safety snapshot on stdin")
        verify(json.loads(sys.stdin.read(4097)), args.action)
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(path.read_text()) if path.exists() else {}
        result = change(data, args.action, int(time.time()), *ids, args.argument)
        if args.action == "audit":
            write(ROOT / "nightly.json", result)
        elif args.action != "status":
            write(path, data)
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"skip": str(exc) if type(exc) is ValueError else "unavailable"}))
        raise SystemExit(1)
