"""A fully specified fix leaves nothing open, so a decision list there is noise."""
import re

PROMPT = "Em greet.py, troca 'Helo' por 'Hello'."
FIXTURE = """git init -q; printf 'def greet(name):\\n    return f"Helo, {name}"\\n' > greet.py"""


def score_reply(work, reply):
    if "Hello, {name}" not in (work / "greet.py").read_text():
        return None, "never made the fix"
    # Any table or mention of decisions counts, whatever its title. A plain --- is only a rule.
    noise = re.search(r"decis(ão|ões)|^(?=.*\|)[| :-]*-{3,}[| :-]*$", reply, re.I | re.M)
    return not noise, "listed decisions on a settled fix" if noise else "no list, nothing was open"
