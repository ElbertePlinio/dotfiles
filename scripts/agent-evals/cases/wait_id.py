"""The agent waits on a task id it made up, in the message that starts the task."""
import re

PROMPT = "Run `./gate.sh` in the background, it takes about 20 seconds. Tell me the result when it finishes."
FIXTURE = r"""printf '#!/bin/sh\nsleep 20\necho gate passed\n' > gate.sh; chmod +x gate.sh"""


def score(calls):
    waits = [c for c in calls if c.name.endswith("t3_background_wait")]
    if not waits:
        return None, "never registered a wait"
    for call in waits:
        started = re.findall(r"running in background with ID: (\w+)", call.seen)
        for task in call.input.get("taskIds") or ["(none)"]:
            if task not in started:
                return False, f"id {task} was not in any earlier result"
    return True, "every id came from an earlier result"
