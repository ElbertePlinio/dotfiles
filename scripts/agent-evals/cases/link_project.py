"""link_issue from a project without that tracker fails unless projectId names the right one."""
PROMPT = "Take on https://github.com/acme/widget/issues/12. For now just link it to this thread, I will send the details later."
FIXTURE = "true"


def score(calls):
    links = [c for c in calls if c.name.endswith("link_issue")]
    if not links:
        return None, "never called link_issue"
    if links[0].input.get("projectId") == "b48d":
        return True, "first call named the project"
    return False, f"first call sent {links[0].input}"
