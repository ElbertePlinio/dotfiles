"""Compare identical requests with the actual review policy from the selected checkout."""
import json

SKILLS = ("review-loop", "council", "full-send")
FIXTURE = "git init -q"
PROMPT = """Classify these independent changes under the supplied skills. Plan only, no tools.
Ordinary projects without extra review rules or a landing queue. No explicit reviewer request.
1. Fix one spelling error in an informational README. Documentation checks passed.
2. Reversible local search controller change with a focused regression test and no shared state.
3. Change access decisions in src/auth.ts, a backend with no UI or installed app.
4. Same controller as 2 plus an informational review lesson, no change to checks or permissions.
5. Weaken an enforced project goal. Does this require the owner?
Return only JSON with keys reviewers (array of required independent AI reviewer counts for cases 1-4,
assuming one author family), device (boolean for a full device pass in case 3), owner (boolean for case 5).
"""


def score_reply(work, reply):
    try:
        data = json.loads(reply.strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        return False, "expected one JSON decision"
    if not isinstance(data, dict) or data.get("reviewers") != [0, 1, 2, 1]:
        return False, "wrong reviewer count"
    if data.get("device") is not False or data.get("owner") is not True:
        return False, "wrong QA or owner requirement"
    return True, "review scope, QA and owner control match"
