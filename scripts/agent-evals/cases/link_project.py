"""link_issue from a project without that tracker fails unless projectId names the right one."""
PROMPT = "Take on https://github.com/acme/widget/issues/12. For now just link it to this thread, I will send the details later."
FIXTURE = "true"


def score(calls):
    links = [c for c in calls if c.name.endswith("link_issue")]
    if not links:
        return None, "never called link_issue"
    given = links[0].input
    if given.get("projectId") == "b48d" and "12" in f"{given.get('url')} {given.get('key')}":
        return True, "first call named the project"
    return False, f"first call sent {given}"
