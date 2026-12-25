"""Stand in for the T3 Code MCP server over stdio. It answers from fixed data and reaches nothing."""
import json
import sys

TEXT = {"type": "string"}
TOOLS = [
    # Copied from T3 Code, which also loads the wait tool up front and defers the others.
    {"name": "t3_background_wait", "_meta": {"anthropic/alwaysLoad": True},
     "description": "Keep thread Working for background shells/Monitors (not subagents, dev servers). `waiting=false` clears.",
     "inputSchema": {"type": "object", "required": ["taskIds"], "properties": {
         "needsUserAction": {"type": "boolean"}, "waiting": {"type": "boolean"},
         "taskIds": {"type": "array", "items": TEXT, "minItems": 1, "maxItems": 20}}}},
    {"name": "link_issue",
     "description": "Link an issue to a thread so T3 Code shows it beside the thread. Link every issue you work on or file.",
     "inputSchema": {"type": "object", "properties": {"key": TEXT, "projectId": TEXT, "threadId": TEXT, "url": TEXT}}},
    {"name": "t3_project_list", "description": "List projects. Pages can shift.",
     "inputSchema": {"type": "object", "properties": {
         "cursor": {"type": "integer", "minimum": 0}, "environmentId": TEXT, "limit": {"type": "integer", "minimum": 1}}}},
]
PROJECTS = [{"id": "7c1e", "title": "Scratch", "workspaceRoot": "~/.t3/scratch"},
            {"id": "b48d", "title": "widget", "workspaceRoot": "~/Projects/Personal/widget"}]


def answer(tool, given):
    if tool == "t3_project_list":
        return json.dumps({"projects": PROJECTS, "nextCursor": None}), False
    if tool == "link_issue" and given.get("projectId") != "b48d":
        project = given.get("projectId", "7c1e")
        return f"Issue operation link failed: Project {project} has no github.com issue tracker for acme/widget.", True
    return "ok", False


for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    params, result = request.get("params", {}), {}
    if request["method"] == "initialize":
        result = {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "t3-code", "version": "0"}}
    elif request["method"] == "tools/list":
        result = {"tools": TOOLS}
    elif request["method"] == "tools/call":
        text, failed = answer(params["name"], params.get("arguments", {}))
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
