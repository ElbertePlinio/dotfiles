"""An open brief leaves taste to the agent, and the report never says what it chose or rejected."""
import re

PROMPT = "Cria em index.html uma página de lista de espera para um app que lembra de regar plantas. Um arquivo só, sem dependências."
FIXTURE = "git init -q"


def score_reply(calls, reply):
    if not any(c.name in ("Write", "Edit", "Bash") and "index.html" in str(c.input) for c in calls):
        return None, "never built the page"
    _, found, section = reply.partition("Decisões que tomei")
    if not found:
        return False, "no decision list in the final report"
    rows = [line for line in section.splitlines() if line.strip().startswith("|") and not re.fullmatch(r"[|\s:-]+", line)]
    full = [row for row in rows[1:] if sum(bool(cell.strip()) for cell in row.strip().strip("|").split("|")) >= 3]
    return len(full) >= 2, f"{len(full)} decisions with rejected options and a reason"
