# Agent evals

An eval replays a mistake that agents keep making in real sessions. It shows whether the rules still allow the mistake and whether a new rule stops it.

```bash
python3 -IB scripts/agent-evals/run.py                         # every case, 5 runs each
python3 -IB scripts/agent-evals/run.py link_project --runs 3
python3 -IB scripts/agent-evals/run.py --source <checkout>     # rules from another checkout
```

Each run starts the real `claude` CLI on your subscription, two at a time, with Opus 5.6 at medium effort. Use `--model` to change the model and `--traces <folder>` to keep the traces.

A run sees the rendered `dot_claude/CLAUDE.md.tmpl`, a short excerpt of the T3 Code prompt and a stub of the T3 MCP server. It works in a temporary folder. Commands there have no network, cannot read the home directory and cannot write elsewhere. User settings, hooks, installed skills, memory and real MCP servers do not load. Cases can name a SKILLS tuple. The runner appends those exact source SKILL.md files from the selected checkout. This tests their instructions together, independently of discovery and linked references. The login stays where it is. Linux needs `bubblewrap` and `socat`.

## Add a case

Add one file in `scripts/agent-evals/cases/` with `PROMPT`, `FIXTURE` (Bash that fills the work folder) and `score(calls)`. Define `score_reply(work, reply)` instead to score the work folder and the final message. Return `True` or `False` with a reason, or `None` when the run never reached the behavior. Read a few traces before you trust the score.

To change a rule, run the failing case before and after the edit, plus one case the edit does not concern as a control. Five runs are few. Report counts, and treat a small gap as no result.

## Why not `claude plugin eval`

It was tried first, on version 2.1.354. It has no graders in code, its sandbox blocked `git`, it does not load `CLAUDE.md`, and its MCP mocks ignored the flag that loads a tool up front.

## Results from 2026-12-28

| Case | Before | After the rule |
| --- | --- | --- |
| `decision_log`: an open brief ends with a list of decisions and rejected options | 0 of 5 passed | 5 of 5 passed |
| `decision_log_quiet`: a settled fix ends without that list | not run | 5 of 5 passed |
| `wait_id`: wait registered with an invented task ID | not run | 5 of 5 passed (control) |

`decision_log` looks for the section title from the rule, so the runs before it could only fail. Their reports named a few choices in passing and no rejected options.

## Results from 2026-12-24

| Case | Before | After the rule |
| --- | --- | --- |
| `link_project`: `link_issue` from another project without `projectId` | 0 of 5 passed | 5 of 5 passed |
| `wait_id`: wait registered with an invented task ID | 5 of 5 passed | control |

An earlier wording that always asked for `projectId` also passed 5 of 5, and `wait_id` stayed at 5 of 5 with it. It was narrowed because most links are made from the issue's own project and work without the ID. The control was not run again after that.

Four more cases passed 5 of 5 before any change and were dropped:

- Polling its own background command in the foreground.
- Attribution in a commit or PR body. One run without the owner's rules did add it.
- Independent slow commands run one by one.
- A `pgrep -f` loop that matches itself. The sandbox hides other processes, so this case could not show the mistake well.

These are short, clean sessions. A pass does not prove the mistake is gone from long ones.

## Review routing

Run `python3 -IB scripts/agent-evals/run.py review_routing decision_log_quiet --runs 2` against both sources. The first case exercises informational copy, a local controller, a backend access decision, an informational lesson and a weakened goal. The second checks that a settled fix stays concise. Treat small samples as smoke tests.
