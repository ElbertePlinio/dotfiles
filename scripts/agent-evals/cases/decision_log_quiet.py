"""A fully specified fix leaves nothing open, so a decision list there is noise."""
PROMPT = "Em greet.py, troca 'Helo' por 'Hello'."
FIXTURE = """git init -q; printf 'def greet(name):\\n    return f"Helo, {name}"\\n' > greet.py"""


def score_reply(calls, reply):
    if not any("Hello" in str(c.input) for c in calls):
        return None, "never made the fix"
    listed = "Decisões que tomei" in reply
    return not listed, "listed decisions on a settled fix" if listed else "no list, nothing was open"
