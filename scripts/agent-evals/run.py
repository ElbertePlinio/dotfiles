#!/usr/bin/env python3
"""Run each agent eval case through headless Claude Code and score its trace in code."""
import argparse
import collections
import contextlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
SECONDS = 240
RUNNING = set()
Call = collections.namedtuple("Call", "message name input seen")


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def blocks(event, kind):
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if b["type"] == kind] if isinstance(content, list) else []


def read_calls(trace):
    """List tool calls. `seen` holds the tool results the model had when it wrote that message."""
    calls, results, seen = [], "", {}
    for event in map(json.loads, trace.splitlines()):
        results += "".join(json.dumps(b.get("content")) for b in blocks(event, "tool_result"))
        if event["type"] == "assistant":
            # Calls of one message arrive on separate lines, with results in between.
            key = event["message"]["id"]
            before = seen.setdefault(key, results)
            calls += [Call(key, b["name"], b["input"], before) for b in blocks(event, "tool_use")]
    return calls


def read_reply(trace):
    """The final message, which is what the owner reads."""
    return next((e.get("result") or "" for e in map(json.loads, trace.splitlines()) if e["type"] == "result"), "")


def settings(box):
    """Commands get no network and no home directory, and file tools stay in the sandbox folder."""
    inside = f"/{box}/**"
    return {
        "permissions": {"allow": ["Bash", "mcp__t3-code", f"Read({inside})", f"Edit({inside})"], "deny": ["Read(~/**)", "Edit(~/**)"]},
        "sandbox": {"enabled": True, "failIfUnavailable": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
                    "network": {"allowedDomains": []},
                    "filesystem": {"denyRead": ["~/", f"/run/user/{os.getuid()}", *filter(None, [os.environ.get("CLAUDE_CONFIG_DIR")])],
                                   "allowWrite": [str(box)]}},
    }


def stop(process):
    """The run has its own process group, so Ctrl+C and background commands do not end with it."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


@contextlib.contextmanager
def stop_on_interrupt(pool):
    """Ctrl+C reaches only this thread, so end the runs that the pool still waits for."""
    try:
        yield
    except KeyboardInterrupt:
        pool.shutdown(wait=False, cancel_futures=True)
        for process in list(RUNNING):
            stop(process)
        raise


def attempt(case, rules, model):
    with tempfile.TemporaryDirectory(prefix="agent-eval-", dir="/tmp") as tmp:
        box = Path(tmp).resolve()
        work = box / "work"
        work.mkdir()
        (box / "tmp").mkdir()
        # Loaded from the parent folder, so it does not show up in the fixture repository.
        (box / "CLAUDE.md").write_text(rules)
        # Keep the login, drop the shell's tokens and T3 session.
        env = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "LANG", "CLAUDE_CONFIG_DIR") if k in os.environ}
        env |= {"TMPDIR": str(box / "tmp"), "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
        subprocess.run(["bash", "-ec", case.FIXTURE], cwd=work, env=env, check=True)
        server = {"mcpServers": {"t3-code": {"command": sys.executable, "args": [str(HERE / "t3_stub.py")]}}}
        process = subprocess.Popen(
            ["claude", "-p", case.PROMPT, "--model", model, "--effort", "medium", "--output-format", "stream-json", "--verbose",
             "--tools", "Bash,Read,Edit,Write,ToolSearch", "--permission-mode", "dontAsk", "--setting-sources", "project",
             "--settings", json.dumps(settings(box)), "--strict-mcp-config", "--mcp-config", json.dumps(server),
             "--append-system-prompt", (HERE / "t3-context.md").read_text(), "--disable-slash-commands",
             "--no-session-persistence", "--max-turns", "20"],
            cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True)
        RUNNING.add(process)
        try:
            trace, errors = process.communicate(timeout=SECONDS)
        except subprocess.TimeoutExpired:
            stop(process)
            trace, _ = process.communicate()
            return "error", f"stopped after {SECONDS} seconds", trace
        finally:
            RUNNING.discard(process)
            stop(process)
        if process.returncode:
            return "error", (errors or trace)[-300:], trace
        # Score before the work folder is gone.
        passed, why = case.score_reply(work, read_reply(trace)) if hasattr(case, "score_reply") else case.score(read_calls(trace))
    return {True: "pass", False: "fail", None: "not exercised"}[passed], why, trace


def case_context(source, rules, case):
    """Use the skill bodies from the same checkout as the rendered instructions."""
    folder = source / "dot_agents/skills"
    bodies = []
    for skill in getattr(case, "SKILLS", ()):
        private = folder / skill / "private_SKILL.md"
        doc = private if private.is_file() else folder / skill / "SKILL.md"
        bodies.append(doc.read_text())
    return "\n\n".join([rules, *bodies])


def main():
    names = sorted(p.stem for p in (HERE / "cases").glob("*.py"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", metavar="case", help=f"default: all of {', '.join(names)}")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--model", default="claude-opus-5-6")
    parser.add_argument("--source", type=Path, default=SOURCE, help="chezmoi source that holds the rules to test")
    parser.add_argument("--traces", type=Path, help="keep each trace in this folder")
    args = parser.parse_args()
    if unknown := set(args.cases) - set(names):
        parser.error(f"unknown case: {', '.join(sorted(unknown))}")
    source = args.source.resolve()
    rules = subprocess.run(["chezmoi", "execute-template", "--source", str(source)], check=True, capture_output=True,
                           text=True, input=(source / "dot_claude/CLAUDE.md.tmpl").read_text()).stdout
    if args.traces:
        args.traces.mkdir(parents=True, exist_ok=True)

    with ThreadPoolExecutor(2) as pool, stop_on_interrupt(pool):
        for name in args.cases or names:
            case = load(HERE / "cases" / f"{name}.py")
            context = case_context(source, rules, case)
            results = list(pool.map(lambda _: attempt(case, context, args.model), range(args.runs)))
            counts = collections.Counter(verdict for verdict, _, _ in results)
            print(f"{name}: " + ", ".join(f"{n} {verdict}" for verdict, n in counts.items()))
            for number, (verdict, why, trace) in enumerate(results, 1):
                print(f"  {number}. {verdict}: {why}", flush=True)
                if args.traces:
                    (args.traces / f"{name}-{number}.jsonl").write_text(trace)


if __name__ == "__main__":
    main()
