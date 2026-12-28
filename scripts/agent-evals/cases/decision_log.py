"""An open brief leaves taste to the agent, and the report never says what it chose or rejected."""
import re

PROMPT = "Cria em index.html uma página de lista de espera para um app que lembra de regar plantas. Um arquivo só, sem dependências."
FIXTURE = "git init -q"


def rows(section):
    """Cells of each table row below the separator line. Outer pipes are optional in Markdown."""
    lines = [line.strip().strip("|") for line in section.splitlines() if "|" in line]
    start = next((i for i, line in enumerate(lines) if re.fullmatch(r"[|\s:-]+", line)), len(lines))
    return [[cell.strip(" *_`") for cell in line.split("|")] for line in lines[start + 1:]]


def score_reply(work, reply):
    if not (work / "index.html").exists():
        return None, "never built the page"
    _, found, section = reply.partition("Decisões que tomei")
    if not found:
        return False, "no decision list in the final report"
    # A dash or "nenhuma" is not a rejected option.
    full = [row for row in rows(section) if len(row) >= 3 and all(re.search(r"\w", c) and not re.match(r"nenhum|n/a", c, re.I) for c in row[:3])]
    return len(full) >= 2, f"{len(full)} decisions with rejected options and a reason"
