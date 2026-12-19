"""Serialize final validation per GitHub repository and target. Never push or merge."""
import argparse
import contextlib
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path.home() / ".local/state/merge-windows"
MINUTE = 60
LEASE = 30 * MINUTE
HARD_STOP = 60 * MINUTE
WAIT = 5 * MINUTE
RETENTION = 7 * 86400


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fingerprint(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=25,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"})
    require(result.returncode == 0, f"cannot verify {args[0]} {args[1]}")
    return result.stdout.strip()


def repository(url):
    match = re.fullmatch(r"(?:(?:https://|ssh://git@)github\.com/|git@github\.com:)([\w.-]+)/([\w.-]+)/?", url, re.ASCII | re.I)
    require(match, "use the canonical GitHub target remote")
    team, name = (s.lower() for s in match.groups())
    name = name.removesuffix(".git")
    require(team in {"elberteplinio", "pickforge"} and name not in {"", ".", ".."}, "outside owner projects")
    return f"{team}/{name}"


def branch(ref, source=False):
    require(ref and len(ref) <= 200 and not ref.startswith("-"), "invalid branch")
    require(not ref.lower().startswith("devloop-release"), "release automation excluded")
    if source:
        require(not re.fullmatch(r"release/.+-v.+-[a-f0-9]{8}", ref, re.I), "release automation excluded")
    run("git", "check-ref-format", "refs/heads/" + ref)
    return ref


def context(remote, closing=False):
    require(re.fullmatch(r"[\w][\w.-]*", remote, re.ASCII), "invalid remote")
    repo = repository(run("git", "remote", "get-url", remote))
    work = str(Path(run("git", "rev-parse", "--show-toplevel")).resolve())
    lead = os.getenv("T3CODE_THREAD_ID") or os.getenv("CODEX_THREAD_ID") or work
    owner = dict(repo=repo, actor=fingerprint(lead, work), remote=remote)
    if closing:
        return owner
    source = branch(run("git", "symbolic-ref", "--short", "HEAD"), source=True)
    return owner | dict(source=fingerprint(source), topic=source)


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as fp:
        try:
            json.dump(data, fp, separators=(",", ":"))
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(fp.name, path)
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            Path(fp.name).unlink(missing_ok=True)


def pipe(ticket):
    require(re.fullmatch("[0-9a-f]{32}", ticket), "invalid ticket")
    return ROOT / ("wait-" + ticket)


def notify(ticket, signal=False):
    try:
        fd = os.open(pipe(ticket), os.O_NONBLOCK | os.O_WRONLY | os.O_NOFOLLOW)
    except OSError as exc:
        if exc.errno not in (errno.ENOENT, errno.ENXIO):
            raise
        return False
    try:
        if signal:
            try:
                os.write(fd, b"+")
            except BlockingIOError:
                pass  # A pending byte already wakes this reader.
        return True
    except BrokenPipeError:
        return False
    finally:
        os.close(fd)


def target(row):
    return row["repo"], row["base"]


def close(state, row, now, outcome):
    if not row["start"]:
        notify(row["id"], True)
        pipe(row["id"]).unlink(missing_ok=True)
    state["queue"].remove(row)
    if outcome == "merged":
        successor = next((r for r in state["queue"] if target(r) == target(row)), None)
        if successor:
            successor["previous_deadline"] = row["until"]
    state["history"].append({k: row[k] for k in ("repo", "base", "joined", "start", "until", "advance")}
                            | dict(end=now, outcome=outcome))


def expire(state, now):
    state["history"] = [r for r in state["history"] if now - r["end"] < RETENTION]
    for row in state["queue"][:]:
        require(now >= max(row["joined"], row["start"]), "clock moved backwards")
        if row["until"] <= now:
            close(state, row, now, "expired" if row["start"] else "abandoned")


def first_waiters(state):
    seen = set()
    for row in state["queue"]:
        if target(row) not in seen and not row["start"]:
            yield row["id"]
        seen.add(target(row))


def persist(path, state, before):
    after = json.dumps(state)
    if after != before:
        write_json(path, state)
        for ticket in first_waiters(state):
            notify(ticket, True)
    return after


@contextlib.contextmanager
def transaction(init=False):
    if init:
        ROOT.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(ROOT.is_dir() and not ROOT.is_symlink() and ROOT.stat().st_uid == os.getuid()
            and ROOT.stat().st_mode & 0o077 == 0, "use the configured owner host")
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = ROOT / "state.json"
        if init:
            require(not path.exists(), "already initialized")
            write_json(path, dict(version=1, host=socket.gethostname(), queue=[], history=[]))
        state = json.loads(path.read_text())
        require(state["version"] == 1 and state["host"] == socket.gethostname(), "wrong queue host or version")
        before = json.dumps(state)
        now = int(time.time())
        expire(state, now)
        # A later rejected request must not roll back expiry or its wake.
        before = persist(path, state, before)
        yield state, now
        persist(path, state, before)


def label(row):
    return f"#{row['pr']}" if row.get("pr") else row["label"]


def snapshot(state):
    return [dict(repo=r["repo"], base=r["base"], item=label(r), owner=r.get("topic", r["actor"][:8]), joined=r["joined"],
                 start=r["start"], until=r["until"], advance=r["advance"], phase=r["phase"])
            for r in state["queue"]]


def enqueue(state, ctx, args, ticket, now):
    base, pr, issue = args.base, args.pr, args.issue
    for r in state["queue"]:
        if r["repo"] != ctx["repo"]:
            continue
        require(r["actor"] != ctx["actor"] and r["source"] != ctx["source"]
                and not (pr and pr == r["pr"]), "already queued or active, do not repeat validation")
    name = f"issue #{issue}" if issue else "thread " + ctx["actor"][:8]
    row = dict(ctx, base=base, id=ticket, pr=pr, label=name, joined=now, start=0,
               phase="queued", until=now + WAIT, advance=0)
    state["queue"].append(row)
    return row


def claim(state, row, now):
    front = next(r for r in state["queue"] if target(row) == target(r))
    if front is not row:
        return min(front["until"], row["until"]) - now
    row["advance"] = max(0, row.pop("previous_deadline", now) - now)
    row.update(phase="active", start=now, until=now + LEASE)
    return 0


def owned(state, ctx, ticket):
    row = next((r for r in state["queue"] if r["id"] == ticket), None)
    require(row and all(row[k] == v for k, v in ctx.items()), "stale ticket or different owner")
    return row


def receipt(row, now):
    return dict(action="acquired" if row["start"] else "queued", ticket=row["id"],
                until=row["until"], wait=(row["start"] or now)-row["joined"])


def reserve(ctx, args):
    ticket = secrets.token_hex(16)
    with transaction() as (state, now):
        row = enqueue(state, ctx, args, ticket, now)
        claim(state, row, now)
        return receipt(row, now)


@contextlib.contextmanager
def channel(ctx, ticket):
    path = pipe(ticket)
    with contextlib.ExitStack() as stack:
        with transaction() as (state, now):
            owned(state, ctx, ticket)
            if not path.exists():
                os.mkfifo(path, 0o600)
            require(path.is_fifo(), "not a wait channel")
            reader = stack.enter_context(path.open("rb+", buffering=0))
            fcntl.flock(reader, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield reader
        finally:
            path.unlink(missing_ok=True)


def wait_turn(ctx, ticket):
    with channel(ctx, ticket) as reader:
        while True:
            with transaction() as (state, now):
                row = owned(state, ctx, ticket)
                if row["start"]:
                    require(row["phase"] == "active", "already validating")
                    return receipt(row, now)
                row["until"] = now + WAIT
                delay = claim(state, row, now)
                if not delay:
                    return receipt(row, now)
            if select.select([reader], [], [], min(delay, MINUTE))[0]:
                reader.read(4096)


def clean_head():
    require(not run("git", "status", "--porcelain"), "commit or isolate changes first")
    return run("git", "rev-parse", "HEAD")


def revision(row):
    base = row["base"]
    result = run("git", "ls-remote", "--exit-code", "--refs", row["remote"], "refs/heads/" + base)
    sha, ref = result.split()
    require(ref == "refs/heads/" + base and re.fullmatch("[a-f0-9]{40}", sha), "target missing")
    head = clean_head()
    run("git", "merge-base", "--is-ancestor", sha, head)
    require(head != sha, "nothing to deliver")
    return dict(head=head, revision=sha)


def pull(row, pr):
    require(not row["pr"] or row["pr"] == pr, "different PR")
    fields = "number,headRefOid,headRefName,isCrossRepository,baseRefOid,baseRefName,state,mergeable,isDraft,mergeCommit"
    data = json.loads(run("gh", "pr", "view", str(pr), "-R", row["repo"], "--json", fields))
    require(not data["isCrossRepository"] and data["number"] == pr and data["baseRefName"] == row["base"],
            "PR or revision changed")
    require(data["headRefOid"] == row["head"] and fingerprint(data["headRefName"]) == row["source"],
            "PR or revision changed")
    return data


def verify_mergeable(row, data, pr):
    if data["mergeable"] == "UNKNOWN":
        alternate = json.loads(run("gh", "api", f'repos/{row["repo"]}/pulls/{pr}'))
        require(alternate.get("mergeable") is True and alternate["head"]["sha"] == row["head"]
                and alternate["base"]["sha"] == row["revision"], "unconfirmed mergeability")
        require(alternate["state"] == "open" and not alternate["draft"], "unconfirmed mergeability")
    else:
        require(data["mergeable"] == "MERGEABLE", "cannot merge")


def evidence(row, args):
    if args.action == "pin":
        require(row["phase"] == "active", "already pinned")
        return revision(row) | dict(phase="validating")
    require(row["phase"] in ("validated", "ready", "ci"), "complete validation first")
    data = pull(row, args.pr)
    if args.action == "merged":
        require(row["phase"] == "ready" and data["state"] == "MERGED"
                and data["baseRefOid"] == row["revision"] and data["mergeCommit"]["oid"] == args.sha,
                "unverified merge or target changed at merge")
        return {}
    require(data["state"] == "OPEN" and not data["isDraft"]
            and data["baseRefOid"] == row["revision"], "PR not ready or base changed")
    require(all(row[k] == v for k, v in revision(row).items()), "revalidate changed inputs")
    if args.action == "ci":
        return dict(pr=args.pr, phase="ci", until=row["start"] + HARD_STOP)
    verify_mergeable(row, data, args.pr)
    return dict(pr=args.pr, phase="ready")


def change(ctx, args):
    with transaction() as (state, now):
        original = owned(state, ctx, args.ticket)
        require(original["start"] or args.action == "release", "still waiting")
        require(original["phase"] != "running", "stop the validation process first")
    updates = {}
    if args.action in ("pin", "check", "merged", "ci"):
        updates = evidence(original, args)
    with transaction() as (state, now):
        row = owned(state, ctx, args.ticket)
        require(row == original, "window changed during verification")
        if args.action in ("merged", "release"):
            close(state, row, now, args.action)
        elif args.action == "renew":
            row["until"] = max(row["until"], min(row["start"] + HARD_STOP, now + LEASE))
        else:
            if args.action in ("check", "ci"):
                require(not any(r is not row and r["repo"] == row["repo"] and r["pr"] == args.pr
                                for r in state["queue"]), "PR already queued")
                require(updates.get("until", row["until"]) - now >= 120, "renew or requeue before merge")
            row.update(updates)
        return dict(action=args.action, until=row["until"], head=row.get("head"), base=row.get("revision"))


def interrupted(signum, frame):
    raise InterruptedError("validation interrupted")


@contextlib.contextmanager
def interruptions():
    old = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGHUP, signal.SIGTERM)}
    try:
        yield
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


def stop_group(proc):
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def check_client(args):
    client = getattr(args, "client", None)
    require(client is None or os.getppid() == client, "validation client disconnected")


def supervise(ctx, args, until):
    check_client(args)
    heartbeat = time.time() + MINUTE
    proc = subprocess.Popen(args.command, start_new_session=True, stdout=sys.stderr)
    try:
        while True:
            remaining = until - time.time() - 5
            require(remaining > 0, "validation deadline reached")
            try:
                result = proc.wait(timeout=min(1, remaining))
                check_client(args)
                require(result == 0, "validation command failed")
                return
            except subprocess.TimeoutExpired:
                check_client(args)
                if time.time() < heartbeat:
                    continue
                heartbeat = time.time() + MINUTE
                with transaction() as (state, now):
                    row = owned(state, ctx, args.ticket)
                    require(row["phase"] == "running", "lost validation window")
                    until = row["until"] = min(row["start"] + HARD_STOP, now + LEASE)
    except BaseException:
        stop_group(proc)
        raise


def validate(ctx, args):
    require(args.command, "supply a validation command")
    with interruptions():
        with transaction() as (state, now):
            row = owned(state, ctx, args.ticket)
            require(row["phase"] in ("validating", "validated"), "pin before running checks")
            row.update(phase="running", until=min(row["start"] + HARD_STOP, now + LEASE))
        try:
            supervise(ctx, args, row["until"])
            require(context(args.remote) == ctx and all(row[k] == v for k, v in revision(row).items()),
                    "validation inputs changed")
            with transaction() as (state, now):
                check_client(args)
                current = owned(state, ctx, args.ticket)
                require(current["phase"] == "running", "lost validation window")
                current["phase"] = "validated"
        except (ValueError, OSError, subprocess.SubprocessError, KeyboardInterrupt):
            with transaction() as (state, now):
                close(state, owned(state, ctx, args.ticket), now, "release")
            raise ValueError("validation failed or inputs changed, window released") from None
    return dict(action="validated", head=row["head"], base=row["revision"])


def validation_client(ctx, args):
    # Isolate supervision from a harness killing its command or process group.
    # Only this live child owns the job. Never signal a PID from saved state.
    args.client = os.getpid()
    worker = os.fork()
    if not worker:
        os.setsid()
        return validate(ctx, args)
    try:
        with interruptions():
            _, status = os.waitpid(worker, 0)
    except (InterruptedError, KeyboardInterrupt):
        with contextlib.suppress(ProcessLookupError):
            os.kill(worker, signal.SIGTERM)
        _, status = os.waitpid(worker, 0)
    raise SystemExit(0 if status == 0 else 1)


def number(value):
    require(re.fullmatch(r"[1-9][0-9]{0,9}", value), "invalid number")
    return int(value)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", default="origin")
    subs = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "status", "enter", "pin", "check", "renew", "merged", "release", "validate", "wait", "ci"):
        cmd = subs.add_parser(action)
        if action == "enter":
            cmd.add_argument("base", type=branch)
            group = cmd.add_mutually_exclusive_group()
            group.add_argument("--pr", type=number)
            group.add_argument("--issue", type=number)
        if action in ("pin", "check", "renew", "merged", "release", "validate", "wait", "ci"):
            cmd.add_argument("ticket")
        if action in ("check", "merged", "ci"):
            cmd.add_argument("pr", type=number)
        if action == "validate":
            cmd.add_argument("command", nargs=argparse.REMAINDER)
        if action == "merged":
            cmd.add_argument("sha")
    args = parser.parse_args()
    if args.action == "validate" and args.command[:1] == ["--"]:
        args.command = args.command[1:]
    return args


def main():
    os.umask(0o077)
    args = arguments()
    if args.action in ("init", "status"):
        with transaction(init=args.action == "init") as (state, now):
            return dict(queue=snapshot(state), at=now)
    ctx = context(args.remote, closing=args.action in ("release", "merged"))
    if args.action == "enter":
        return reserve(ctx, args)
    if args.action == "wait":
        return wait_turn(ctx, args.ticket)
    if args.action == "validate":
        return validation_client(ctx, args)
    return change(ctx, args)


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        print(json.dumps(dict(action="stop", reason=str(exc) if isinstance(exc, ValueError)
                              else "unavailable or invalid queue or revision")))
        sys.exit(1)
