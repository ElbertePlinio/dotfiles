#!/usr/bin/env python3
"""Deterministic helpers for the review-lessons skill.

  lessons.py where                         print the lesson store for this repo
  lessons.py init (--repo-local | --workspace DIR)
                                           create a store with core.md and checks.json
  lessons.py harvest --pr N [--pr M ...]   print the review points of PRs as JSON
  lessons.py harvest --mine --limit 30     the same for your latest merged PRs
  lessons.py harvest --all                 cache all GitHub PRs with review activity
  lessons.py route [--base REF] [--path PATH] [--query TEXT]            list the lesson files that apply to the diff
  lessons.py check [--base REF] [--head REF]
                                           grep added lines for the rules in checks.json
  lessons.py audit                         report size, recurrence, staleness and near copies

Run inside the target repo or one of its worktrees. Runs on Python 3.9 with the standard library.
GitHub uses the gh CLI. Bitbucket Cloud reads BITBUCKET_EMAIL and BITBUCKET_API_TOKEN, or
BITBUCKET_TOKEN_FILE holding "email:token". The store layout is in references/format.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, NoReturn

BODY_LIMIT = 1500
CORE_BUDGET = 150
TOPIC_BUDGET = 200
NOTE_MARK = "responding on behalf of"


def die(msg: str, code: int = 2) -> NoReturn:
    print(f"lessons.py: {msg}", file=sys.stderr)
    sys.exit(code)


def _git_env() -> dict:
    local = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True).stdout.split()
    drop = set(local) | {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_CEILING_DIRECTORIES"}
    return {k: v for k, v in os.environ.items() if k not in drop}


GIT_ENV = _git_env()


def git(*args: str, cwd: str | None = None, check: bool = True) -> str:
    proc = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=cwd, capture_output=True, text=True,
                          env=GIT_ENV)
    if check and proc.returncode != 0:
        die(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip() if proc.returncode == 0 else ""


def repo_root() -> Path:
    root = git("rev-parse", "--show-toplevel", check=False)
    if not root:
        die("run inside a git repo or worktree")
    return Path(root)


def main_checkout(root: Path) -> Path:
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=str(root), check=False)
    return Path(common).parent if common else root


def remote_info(root: Path) -> tuple[str, str, str]:
    """Return (host, owner, name) from origin, or ("", "", basename)."""
    url = git("remote", "get-url", "origin", cwd=str(root), check=False)
    m = re.search(r"(github\.com|bitbucket\.org)[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    if m:
        return m.group(1), m.group(2), m.group(3)
    m = re.search(r"([^/:]+?)(?:\.git)?/?$", url)
    return "", "", m.group(1) if url and m else main_checkout(root).name


def find_store(root: Path, override: str | None = None) -> Path | None:
    if override:
        return Path(override).expanduser().resolve()
    local = root / ".agents" / "lessons"
    if (local / "core.md").is_file():
        return local
    name = remote_info(root)[2]
    home = Path.home().resolve()
    for start in (root, main_checkout(root)):
        for parent in start.resolve().parents:
            candidate = parent / ".agents" / "lessons" / name
            if (candidate / "core.md").is_file():
                return candidate
            if parent == home:
                break
    return None


def require_store(root: Path, override: str | None) -> Path:
    store = find_store(root, override)
    if not store:
        die("no lesson store for this repo; run `lessons.py init` first (see SKILL.md)")
    return store


# ---------- where / init ----------

CORE_TEMPLATE = """# Review lessons

Lessons from reviews of this repo. Read this file before you change code or review a change.
Topic files load only when `lessons.py route` lists them for the diff.

## Topics

| File | Read when |
|---|---|

## Rules for almost any change

## Known false positives
"""


def cmd_where(args: argparse.Namespace) -> None:
    root = repo_root()
    store = find_store(root, args.store)
    if not store:
        die("no lesson store for this repo", 1)
    print(store)


def cmd_init(args: argparse.Namespace) -> None:
    root = repo_root()
    name = remote_info(root)[2]
    if args.repo_local:
        store = root / ".agents" / "lessons"
    else:
        ws = Path(args.workspace).expanduser().resolve()
        if not ws.is_dir():
            die(f"workspace {ws} does not exist")
        store = ws / ".agents" / "lessons" / name
    existing = find_store(root)
    if existing:
        die(f"a store already exists at {existing}", 1)
    if any((store / f).exists() for f in ("core.md", "checks.json")):
        die(f"{store} already holds store files; refusing to overwrite them", 1)
    store.mkdir(parents=True, exist_ok=True)
    (store / "core.md").write_text(CORE_TEMPLATE)
    (store / "checks.json").write_text("[]\n")
    ignore = store / ".gitignore"
    lines = ignore.read_text().splitlines() if ignore.exists() else []
    if ".harvest/" not in lines:
        ignore.write_text("\n".join([*lines, ".harvest/"]) + "\n")
    print(store)


# ---------- harvest ----------

def clip(text: str | None) -> str:
    text = (text or "").strip()
    return text if len(text) <= BODY_LIMIT else text[:BODY_LIMIT] + " [...]"


def gh_json(args: list[str]) -> Any:
    proc = subprocess.run(["gh", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        die(f"gh {' '.join(args[:3])} failed: {proc.stderr.strip()}")
    return json.loads(proc.stdout)


GH_QUERY = """
query($owner:String!,$name:String!,$number:Int!,$cursor:String){
  repository(owner:$owner,name:$name){databaseId pullRequest(number:$number){
    number title url state mergedAt author{login}
    reviewThreads(first:50,after:$cursor){pageInfo{hasNextPage endCursor}
      nodes{isResolved isOutdated path line originalLine
        id comments(first:30){pageInfo{hasNextPage endCursor} nodes{author{login __typename} body url createdAt}}}}
  }}}
"""


def gh_author(node: dict | None) -> tuple[str, str]:
    node = node or {}
    login = node.get("login") or "ghost"
    bot = node.get("__typename") == "Bot" or login.endswith("[bot]")
    return login, "bot" if bot else "human"


def gh_threads(owner: str, name: str, number: int) -> tuple[dict, list]:
    threads, cursor = [], None
    while True:
        args = ["api", "graphql", "-f", f"query={GH_QUERY}", "-F", f"owner={owner}", "-F", f"name={name}",
                "-F", f"number={number}"]
        if cursor:
            args += ["-F", f"cursor={cursor}"]
        repo = gh_json(args)["data"]["repository"]
        pr = repo["pullRequest"]
        pr["repo_id"] = repo["databaseId"]
        page = pr["reviewThreads"]
        for thread in page["nodes"]:
            comments = thread["comments"]
            info = comments["pageInfo"]
            while info["hasNextPage"]:
                query = """query($id:ID!,$after:String!){node(id:$id){... on PullRequestReviewThread{
                  comments(first:100,after:$after){pageInfo{hasNextPage endCursor}
                    nodes{author{login __typename} body url createdAt}}}}}"""
                more = gh_json(["api", "graphql", "-f", f"query={query}", "-f", f"id={thread['id']}",
                                "-f", f"after={info['endCursor']}"])["data"]["node"]["comments"]
                comments["nodes"].extend(more["nodes"])
                info = more["pageInfo"]
            threads.append(thread)
        if not page["pageInfo"]["hasNextPage"]:
            return pr, threads
        cursor = page["pageInfo"]["endCursor"]


def gh_thread_point(t: dict, pr_author: str) -> dict:
    first, rest = t["comments"]["nodes"][0], t["comments"]["nodes"][1:]
    login, kind = gh_author(first.get("author"))
    replies = []
    for c in rest:
        who = gh_author(c.get("author"))[0]
        replies.append({"author": who, "by_pr_author": who == pr_author, "body": clip(c.get("body"))})
    return {"type": "thread", "path": t.get("path"), "line": t.get("line") or t.get("originalLine"),
            "resolved": t.get("isResolved"), "outdated": t.get("isOutdated"), "author": login,
            "author_type": kind, "body": clip(first.get("body")), "url": first.get("url"),
            "date": (first.get("createdAt") or "")[:10], "replies": replies}


def gh_rest_points(path: str, kind: str, date_key: str, pr_author: str) -> list:
    """Review bodies or PR comments from people other than the PR author, minus our own reply notes."""
    points = []
    for item in (item for page in gh_json(["api", path, "--paginate", "--slurp"]) for item in page):
        user = item.get("user") or {}
        body = (item.get("body") or "").strip()
        if not body or user.get("login") == pr_author or NOTE_MARK in body:
            continue
        point = {"type": kind, "author": user.get("login"),
                 "author_type": "bot" if user.get("type") == "Bot" else "human", "body": clip(body),
                 "url": item.get("html_url"), "date": (item.get(date_key) or "")[:10]}
        if kind == "review":
            point["state"] = item.get("state")
        points.append(point)
    return points


def gh_pr(owner: str, name: str, number: int, counts: dict | None = None) -> dict:
    pr, threads = gh_threads(owner, name, number)
    pr_author = (pr.get("author") or {}).get("login", "")
    points = [gh_thread_point(t, pr_author) for t in threads if t["comments"]["nodes"]]
    if counts is None or counts["reviews"]["totalCount"]:
        points += gh_rest_points(f"repos/{owner}/{name}/pulls/{number}/reviews", "review", "submitted_at", pr_author)
    if counts is None or counts["comments"]["totalCount"]:
        points += gh_rest_points(f"repos/{owner}/{name}/issues/{number}/comments", "comment", "created_at", pr_author)
    return {"repo_id": pr["repo_id"], "number": pr["number"], "title": pr["title"], "url": pr["url"], "state": pr["state"],
            "merged_at": pr.get("mergedAt"), "author": pr_author, "points": points}


GH_INDEX = """
query($owner:String!,$name:String!,$cursor:String){
  repository(owner:$owner,name:$name){
    databaseId pullRequests(first:50,after:$cursor,orderBy:{field:CREATED_AT,direction:ASC}){
      totalCount pageInfo{hasNextPage endCursor}
      nodes{number updatedAt reviews{totalCount} reviewThreads{totalCount} comments{totalCount}}
    }
  }
}
"""


def gh_index(owner: str, name: str) -> tuple[int, list]:
    items, cursor, repo_id = {}, None, None
    while True:
        args = ["api", "graphql", "-f", f"query={GH_INDEX}", "-f", f"owner={owner}", "-f", f"name={name}"]
        if cursor:
            args += ["-f", f"cursor={cursor}"]
        repo = gh_json(args)["data"]["repository"]
        if repo_id is not None and repo_id != repo["databaseId"]:
            die("repository changed during collection")
        repo_id = int(repo["databaseId"])
        page = repo["pullRequests"]
        for pr in page["nodes"]:
            items[pr["number"]] = pr
        if not page["pageInfo"]["hasNextPage"]:
            if len(items) != page["totalCount"]:
                die("incomplete PR index, retry collection")
            return repo_id, list(items.values())
        cursor = page["pageInfo"]["endCursor"]


def save_json(path: Path, obj: dict) -> None:
    import tempfile
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with tmp:
            json.dump(obj, tmp, ensure_ascii=False)
        os.replace(tmp.name, path)
    except BaseException:
        Path(tmp.name).unlink(missing_ok=True)
        raise


def cached_pr(owner: str, name: str, repo_id: int, item: dict, path: Path, cycle: str | None) -> dict:
    """The PR from the cache, collected again when the index, the identity or the refresh cycle changed."""
    number = item["number"]
    saved = json.loads(path.read_text()) if path.exists() else {}
    fresh = saved.get("index") == item and (not cycle or saved.get("cycle") == cycle)
    if fresh and saved["pr"]["repo_id"] == repo_id and saved["pr"]["number"] == number:
        return saved["pr"]
    pr = gh_pr(owner, name, number, item)
    if pr["number"] != number or pr["repo_id"] != repo_id:
        die("PR identity changed during collection")
    if sum(x["type"] == "thread" for x in pr["points"]) != item["reviewThreads"]["totalCount"]:
        die(f"thread count changed for PR #{number}, retry collection")
    save_json(path, {"index": item, "pr": pr, "cycle": cycle})
    return pr


def gh_history(owner: str, name: str, refresh: bool) -> dict:
    repo_id, index = gh_index(owner, name)
    cache = Path.home() / ".pickforge" / "review-lessons" / str(repo_id)
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = cache / "refresh.json"
    cycle = json.loads(marker.read_text())["cycle"] if marker.exists() else None
    if refresh and not cycle:
        cycle = os.urandom(16).hex()
        save_json(marker, {"cycle": cycle})
    active = [item for item in index if any(item[k]["totalCount"] for k in ("reviews", "reviewThreads", "comments"))]
    prs = [cached_pr(owner, name, repo_id, item, cache / f"pr-{item['number']}.json", cycle) for item in active]
    counts = {"prs": len(index), "with_activity": len(prs), "points": sum(len(p["points"]) for p in prs)}
    save_json(cache / "index.json", {"repo": f"{owner}/{name}", "index": index, "counts": counts})
    if cycle:
        save_json(marker, {"cycle": None})
    return {"repo": f"github.com/{owner}/{name}", "repo_id": repo_id, "prs": prs, "counts": counts}


def gh_mine(owner: str, name: str, limit: int) -> list[int]:
    data = gh_json(["pr", "list", "--repo", f"{owner}/{name}", "--author", "@me", "--state", "merged",
                    "--limit", str(limit), "--json", "number"])
    return [d["number"] for d in data]


def bb_auth() -> str:
    import base64
    pair = ""
    token_file = os.environ.get("BITBUCKET_TOKEN_FILE")
    if token_file:
        pair = Path(token_file).expanduser().read_text().strip()
    elif os.environ.get("BITBUCKET_EMAIL") and os.environ.get("BITBUCKET_API_TOKEN"):
        pair = f"{os.environ['BITBUCKET_EMAIL']}:{os.environ['BITBUCKET_API_TOKEN']}"
    if ":" not in pair:
        die("Bitbucket needs BITBUCKET_EMAIL and BITBUCKET_API_TOKEN, or BITBUCKET_TOKEN_FILE with email:token")
    return "Basic " + base64.b64encode(pair.encode()).decode()


def bb_get(url: str, auth: str) -> dict:
    import urllib.request
    import urllib.error
    req = urllib.request.Request(url, headers={"Authorization": auth, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        die(f"Bitbucket {err.code} for {url.split('?')[0]}")
    return {}


def bb_pages(url: str, auth: str):
    while url:
        page = bb_get(url, auth)
        yield from page.get("values", [])
        url = page.get("next") or ""


BB_API = "https://api.bitbucket.org/2.0/repositories"


def bb_user(user: dict | None) -> tuple[str, str]:
    user = user or {}
    name = user.get("nickname") or user.get("display_name") or "unknown"
    return name, "human" if user.get("type", "user") == "user" else "bot"


def bb_link(obj: dict) -> str | None:
    return ((obj.get("links") or {}).get("html") or {}).get("href")


def bb_point(c: dict, replies: list, pr_author: str) -> dict | None:
    author, kind = bb_user(c.get("user"))
    body = (c.get("content") or {}).get("raw", "")
    if not body.strip() or (author == pr_author and NOTE_MARK in body):
        return None
    inline = c.get("inline") or {}
    answers = []
    for r in replies:
        who = bb_user(r.get("user"))[0]
        answers.append({"author": who, "by_pr_author": who == pr_author,
                        "body": clip((r.get("content") or {}).get("raw"))})
    return {"type": "thread" if inline else "comment", "path": inline.get("path"),
            "line": inline.get("to") or inline.get("from"), "resolved": bool(c.get("resolution")),
            "outdated": bool(inline.get("outdated")), "author": author, "author_type": kind, "body": clip(body),
            "url": bb_link(c), "date": (c.get("created_on") or "")[:10], "replies": answers}


def bb_pr(ws: str, name: str, number: int, auth: str) -> dict:
    pr = bb_get(f"{BB_API}/{ws}/{name}/pullrequests/{number}", auth)
    pr_author = bb_user(pr.get("author"))[0]
    raw = [c for c in bb_pages(f"{BB_API}/{ws}/{name}/pullrequests/{number}/comments?pagelen=100", auth)
           if not c.get("deleted")]
    replies: dict[int, list] = {}
    for c in raw:
        parent = (c.get("parent") or {}).get("id")
        if parent:
            replies.setdefault(parent, []).append(c)
    tops = [bb_point(c, replies.get(c["id"], []), pr_author) for c in raw if not (c.get("parent") or {}).get("id")]
    points = [pt for pt in tops if pt]
    for p in pr.get("participants", []):
        if p.get("state") == "changes_requested":
            who, kind = bb_user(p.get("user"))
            points.append({"type": "review", "state": "CHANGES_REQUESTED", "author": who, "author_type": kind,
                           "body": "", "url": bb_link(pr), "date": ""})
    return {"number": number, "title": pr.get("title"), "url": bb_link(pr), "state": pr.get("state"),
            "merged_at": pr.get("updated_on") if pr.get("state") == "MERGED" else None,
            "author": pr_author, "points": points}


def bb_mine(ws: str, name: str, limit: int, auth: str) -> list[int]:
    import urllib.parse
    me = bb_get("https://api.bitbucket.org/2.0/user", auth)
    q = urllib.parse.quote(f'state="MERGED" AND author.uuid="{me.get("uuid")}"')
    numbers = []
    for pr in bb_pages(f"{BB_API}/{ws}/{name}/pullrequests?q={q}&sort=-updated_on&pagelen=50", auth):
        numbers.append(pr["id"])
        if len(numbers) >= limit:
            break
    return numbers


MEMORY_DB = Path(os.environ.get("AI_MEMORY_DB", "~/.local/share/ai-memory/db/memory.sqlite")).expanduser()
FINDING = re.compile(r"^\s*(?:[-*]\s*)?\*{0,2}([A-Z]{1,3}\d+(?:-\d+)?)\*{0,2} ?\[(blocker|should|nit)\]\s*(.*)")
ROUND = re.compile(r"(?:,?\s*\(?\b(?:round\s*\d+|r\d+(?=\s*:))\b\)?(?:\s*:)?|\s*\(retry[^)]*\)?|\s*\bretry\s*\d*\b)", re.I)
HOME_PATH = re.compile("(?:" + "|".join(sorted({re.escape(str(Path.home())), re.escape(str(Path.home().resolve()))}))
                       + r")/[^\s)\]`'\"]+")
REL_PATH = re.compile(r"[\w.@\[\]()+$-]+(?:/[\w.@\[\]()+$-]+)+\.\w+")


def finding_status(text: str) -> str:
    """Read only an outcome label that starts the text, such as "Still open." or "Resolved:"."""
    text = re.sub(r"^\s*(?:\[[^\]]*\]\([^)]*\)|`?[\w./@-]+:\d+(?:-\d+)?`?)\s*", "", text)
    m = re.match(r"\W*(still open|not fixed|unresolved|open|resolved|fixed|declined|disputed|withdrawn)\b"
                 r"\s*(?:[.:;,)\-]|$)", text, re.I)
    if not m:
        return ""
    label = m.group(1).lower()
    return "open" if label in ("still open", "not fixed", "unresolved", "open") else label


def series_key(title: str) -> str:
    title = re.sub(r"^\s*(?:sol|neon|fable|opus|astra|gemini)?\s*(?:re-?)?review\s*[:-]?\s*", "", title, flags=re.I)
    return re.sub(r"\s+", " ", ROUND.sub(" ", title)).strip(" :-,").lower()


class Attribution:
    """Decide whether a review finding names this repo, checked against this repo alone.

    Every path a finding cites must be a file in this repo's history. An absolute path must lie in
    this checkout, or in a worktree of this repo: the folder shares this repo's git dir, or it is gone
    and its branch is known here (in this repo's own ai-memory project the file check alone suffices). A finding with no path counts only in this repo's own ai-memory
    project. A workspace session counts only when that workspace holds this repo's lesson store, so a
    wrong guess there stays inside the same client. Other checkouts are never scanned."""

    def __init__(self, root: Path, name: str, former: str | None = None):
        self.checkout = main_checkout(root).resolve()
        self.former = self.checkout.parent / former if former else None
        self.names = "|".join(map(re.escape, sorted({name, former} if former else {name})))
        self.own = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=str(root), check=False)
        refs = git("for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes", cwd=str(root),
                   check=False).splitlines()
        self.branches = {r.split("/", 1)[1] if r.startswith("origin/") else r for r in refs}
        self.branches |= {b.replace("/", "-") for b in self.branches}
        self.tracked = set(filter(None, git("log", "--all", "--format=", "--name-only", cwd=str(root),
                                            check=False).splitlines()))
        self.tracked |= set(filter(None, git("ls-files", cwd=str(root), check=False).splitlines()))

    def file_here(self, rel: str) -> bool:
        rel = re.sub(r"[:#]\d.*$", "", rel)
        return rel in self.tracked or rel.lstrip("([") in self.tracked  # "(src/a.ts)" in prose

    def shares_git(self, folder: Path) -> bool:
        here = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=str(folder), check=False)
        return bool(here) and here == self.own

    def own_abs(self, path: str, own_project: bool) -> bool:
        real = str(Path(path).resolve()) if path.startswith(str(Path.home())) else path
        for candidate in {path, real}:
            if candidate.startswith(f"{self.checkout}/"):
                return self.file_here(candidate[len(str(self.checkout)) + 1:])
            if self.former and candidate.startswith(f"{self.former}/"):
                trusted = self.shares_git(self.former) if self.former.exists() else own_project
                return trusted and self.file_here(candidate[len(str(self.former)) + 1:])
        return self.own_worktree(path, own_project)

    def own_worktree(self, path: str, own_project: bool) -> bool:
        m = re.search(rf"^(.*/\.?worktrees/(?:{self.names}))/(.+)$", path)
        if not m:
            return False
        base, parts = Path(m.group(1)), m.group(2).split("/")
        for depth in range(1, min(len(parts), 5)):
            folder = base.joinpath(*parts[:depth])
            if (folder / ".git").exists():
                return self.shares_git(folder) and self.file_here("/".join(parts[depth:]))
        # A removed worktree: its file must be in this repo's history, and its branch known here unless
        # the session ran in this repo's own ai-memory project (merged branches are often deleted).
        return any((own_project or "/".join(parts[:d]) in self.branches) and self.file_here("/".join(parts[d:]))
                   for d in range(1, min(len(parts), 5)))

    def keeps(self, text: str, own_project: bool) -> bool:
        text = re.sub(r"(?<![\w/])~/", f"{Path.home()}/", text)
        homes = [h.rstrip(".,;:*>!?") for h in HOME_PATH.findall(text)]
        rels = [t.rstrip(".,;:*>!?") for t in REL_PATH.findall(HOME_PATH.sub(" ", text))]
        if not homes and not rels:
            return own_project
        return all(self.own_abs(h, own_project) for h in homes) and all(self.file_here(r) for r in rels)


def open_memory():
    import sqlite3

    if not MEMORY_DB.is_file():
        die(f"no ai-memory store at {MEMORY_DB}; set AI_MEMORY_DB")
    db = sqlite3.connect(f"file:{MEMORY_DB}?mode=ro", uri=True)
    try:
        projects = db.execute("SELECT id, name, identity FROM projects").fetchall()
    except sqlite3.Error as err:
        die(f"unexpected ai-memory schema: {err}")
    return db, projects


def trusted_workspace(root: Path, name: str, checkout: Path) -> Path | None:
    """The workspace folder that holds this repo's workspace store, unless it is broad."""
    store = find_store(root)
    if not (store and store.name == name and store.parent.name == "lessons" and store.parent.parent.name == ".agents"):
        return None
    ws = store.parents[2]
    home = Path.home().resolve()
    if ws in (Path.home(), home, *home.parents) or ws == checkout:
        return None
    if any((ws / d).exists() for d in (".worktrees", "worktrees")):
        return None
    return ws


def review_scopes(projects: list, identity: str, trusted_ws: Path | None) -> list:
    """(project id, workspace or None): this repo's own project, and the trusted workspace project."""
    scopes = []
    for pid, pname, ident in projects:
        if identity and (ident or "").lower() == identity:
            scopes.append((pid, None))
        elif not ident and trusted_ws is not None and pname == trusted_ws.name:
            scopes.append((pid, trusted_ws))
    return scopes


def since_micros(since: str | None) -> int:
    if not since:
        return 0
    from datetime import datetime, timezone
    return int(datetime.strptime(since, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1e6)


def parse_findings(body: str) -> tuple[str, list] | None:
    """Return (verdict, findings) from one stored reviewer reply, or None when it holds no verdict."""
    if "\\n" in body and body.count("\n") < 5:
        body = body.replace("\\n", "\n")  # tool output stored as escaped JSON
    verdict = re.search(r"^VERDICT:\s*(APPROVE|CHANGES)", body, re.M)
    if not verdict:
        return None
    findings, cur = [], None
    for line in body[verdict.start():].splitlines():
        m = FINDING.match(line)
        if m:
            cur = {"id": m.group(1), "severity": m.group(2), "text": m.group(3)}
            findings.append(cur)
        elif cur and line.strip() and not line.startswith("VERDICT"):
            cur["text"] += " " + line.strip()
        else:
            cur = None
    return verdict.group(1), findings


def review_title(body: str, session: str) -> str:
    head = re.search(r"delegate-task%3A(\S+) \(([^)]*(?:\([^)]*\))?[^)]*)\)", body)
    return head.group(2) if head else f"session {session[:8].lower()}"


def add_round(entry: dict, verdict: str, kept: list, created: int, names: str) -> None:
    sig = (verdict, tuple((f["id"], f["text"][:60]) for f in kept))
    if sig in entry["seen"]:
        return  # the same reply stored twice, as a tool result and a notification
    entry["seen"].add(sig)
    date = time_str(created)
    entry["dates"].append(date)
    for f in kept:
        entry["branches"].update(re.findall(rf"\.worktrees/(?:{names})/([^/\s)]+)/", f["text"]))
        f["text"] = clip(f["text"])[:700]
        f["status"] = finding_status(f["text"])
        f["date"] = date
    entry["rounds"].append({"verdict": verdict, "findings": kept})


def collapse(entry: dict) -> dict:
    """Keep each finding's first full text; later rounds supply its latest status."""
    last: dict[str, dict] = {}
    for r in entry["rounds"]:
        for f in r["findings"]:
            if f["id"] not in last:
                last[f["id"]] = dict(f)
            else:
                last[f["id"]].update(severity=f["severity"], status=f["status"] or last[f["id"]]["status"],
                                     latest=f["text"])
    return {"title": entry["title"], "branches": sorted(entry["branches"]), "first_date": min(entry["dates"]),
            "last_date": max(entry["dates"]), "round_count": len(entry["rounds"]),
            "final_verdict": entry["rounds"][-1]["verdict"], "findings": list(last.values())}


def read_reply(row: tuple, attr: "Attribution", own_project: bool, series: dict) -> int:
    """Add one stored reviewer reply to its series; return how many findings it dropped."""
    body, created, session = row
    parsed = parse_findings(body)
    if not parsed:
        return 0
    verdict, findings = parsed
    kept = [f for f in findings if attr.keeps(f["text"], own_project=own_project)]
    title = review_title(body, session)
    key = f"{session}:{series_key(title) or title.lower()}"
    if kept or key in series:
        entry = series.setdefault(key, {"title": re.sub(r"\s+", " ", ROUND.sub(" ", title)).strip(" :-,"),
                                        "branches": set(), "dates": [], "rounds": [], "seen": set()})
        add_round(entry, verdict, kept, created, attr.names)
    return len(findings) - len(kept)


def session_reviews(root: Path, since: str | None, former: str | None = None) -> list[dict]:
    """Read in-session review rounds (review-loop, Neon, Fable) from the ai-memory store, read-only."""
    db, projects = open_memory()
    host, owner, name = remote_info(root)
    identity = f"{host}/{owner}/{name}".lower() if host else ""
    if former:
        if host != "github.com" or not re.fullmatch(r"[a-zA-Z0-9_.-]+", former) or former in (".", ".."):
            die("--former-name requires a GitHub repository name")
        current = gh_json(["api", f"repos/{owner}/{name}"])
        old = gh_json(["api", f"repos/{owner}/{former}"])
        if current["id"] != old["id"] or current["full_name"].lower() != f"{owner}/{name}".lower():
            die("former name does not resolve to the current GitHub repository")
    attr = Attribution(root, name, former)
    scopes = review_scopes(projects, identity, trusted_workspace(root, name, attr.checkout))
    if former and former.lower() != name.lower():
        scopes += review_scopes(projects, f"{host}/{owner}/{former}".lower(), None)
    series: dict[str, dict] = {}
    dropped = 0
    for pid, ws in scopes:
        rows = db.execute(
            "SELECT body, created_at, hex(session_id) FROM observations WHERE project_id = ? AND created_at >= ? "
            "AND body LIKE '%VERDICT:%' AND body NOT LIKE '%[blocker|should|nit]%' ORDER BY created_at",
            (pid, since_micros(since))).fetchall()
        dropped += sum(read_reply(row, attr, ws is None, series) for row in rows)
    db.close()
    if dropped:
        print(f"lessons.py: dropped {dropped} findings that name another repo or cannot be tied to this one",
              file=sys.stderr)
    return sorted((collapse(e) for e in series.values()), key=lambda s: s["first_date"])


def time_str(us: int) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(us / 1e6, tz=timezone.utc).strftime("%Y-%m-%d")


def emit(out: dict, path: str | None) -> None:
    if not path:
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    save_json(Path(path), out)
    print(f"{path}: {out['counts']}")


def harvest_sessions(root: Path, since: str | None, former: str | None = None) -> dict:
    reviews = session_reviews(root, since, former)
    findings = [f for r in reviews for f in r["findings"]]
    return {"repo": remote_info(root)[2], "source": "ai-memory session reviews", "reviews": reviews,
            "counts": {"reviews": len(reviews), "findings": len(findings),
                       "blocker_or_should": sum(1 for f in findings if f["severity"] != "nit")}}


def forge_prs(host: str, owner: str, name: str, args: argparse.Namespace) -> list:
    if host == "github.com":
        return [gh_pr(owner, name, n) for n in (args.pr or gh_mine(owner, name, args.limit))]
    auth = bb_auth()
    return [bb_pr(owner, name, n, auth) for n in (args.pr or bb_mine(owner, name, args.limit, auth))]


def harvest_forge(root: Path, args: argparse.Namespace) -> dict:
    host, owner, name = remote_info(root)
    if not host:
        die("origin is not a GitHub or Bitbucket Cloud repo")
    if args.all:
        if host != "github.com":
            die("--all requires a GitHub origin")
        local = root / ".agents" / "lessons"
        if find_store(root) != local or (local / "core.md").resolve().parent != local:
            die("--all requires a repo-local lesson store")
        return gh_history(owner, name, args.refresh)
    if not args.pr and not args.mine:
        die("pass --pr N, --mine or --sessions")
    prs = forge_prs(host, owner, name, args)
    points = [x for p in prs for x in p["points"]]
    return {"repo": f"{host}/{owner}/{name}", "prs": prs,
            "counts": {"prs": len(prs), "points": len(points),
                       "human": sum(1 for x in points if x["author_type"] == "human"),
                       "bot": sum(1 for x in points if x["author_type"] == "bot")}}


def cmd_harvest(args: argparse.Namespace) -> None:
    root = repo_root()
    if args.all and args.out:
        output = Path(args.out).resolve()
        worktrees = git("worktree", "list", "--porcelain", "-z", cwd=str(root)).split("\0")
        folders = [Path(row[9:]) for row in worktrees if row.startswith("worktree ")]
        if any(output.is_relative_to(folder.resolve()) for folder in folders):
            die("keep the GitHub backfill outside the repository")
    if args.refresh and not args.all:
        die("--refresh requires --all")
    if args.former_name and not args.sessions:
        die("--former-name requires --sessions")
    emit(harvest_sessions(root, args.since, args.former_name) if args.sessions else harvest_forge(root, args), args.out)


# ---------- route ----------

FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def scalar_or_list(value: str):
    if value.startswith("["):
        return [v.strip().strip("'\"") for v in value.strip("[]").split(",") if v.strip()]
    return value.strip("'\"")


def frontmatter(text: str) -> dict:
    m = FRONT.match(text)
    meta: dict = {}
    key = None
    for line in (m.group(1).splitlines() if m else []):
        item = re.match(r"\s+-\s+(.*)", line)
        kv = re.match(r"([A-Za-z_]+):\s*(.*)", line)
        if item and key:
            meta.setdefault(key, []).append(item.group(1).strip().strip("'\""))
        elif kv:
            key, value = kv.group(1), kv.group(2).strip()
            if value:
                meta[key] = scalar_or_list(value)
    return meta


def topic_files(store: Path) -> list[Path]:
    return sorted(p for p in store.glob("*.md") if p.name != "core.md")


def names(root: Path, *args: str) -> list[str]:
    return [f for f in git(*args, "-z", cwd=str(root)).split("\0") if f]


def untracked(root: Path) -> list[str]:
    return names(root, "ls-files", "--others", "--exclude-standard")


def changed_files(root: Path, base: str, head: str | None) -> list[str]:
    files = names(root, "diff", "--name-only", f"{base}...{head or 'HEAD'}")
    if not head:
        files += names(root, "diff", "--name-only", "HEAD") + untracked(root)
    return sorted(set(f for f in files if not f.startswith(".agents/lessons/")))


def glob_regex(pattern: str) -> str:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return out


def glob_match(path: str, pattern: str) -> bool:
    """`*` and `?` stay inside one folder; `**` crosses folders."""
    return re.fullmatch(glob_regex(pattern), path) is not None


def classify_topics(store: Path, files: list[str]) -> tuple[list, list]:
    read, judge = [], []
    for topic in topic_files(store):
        meta = frontmatter(topic.read_text())
        globs = meta.get("paths") or []
        globs = [globs] if isinstance(globs, str) else globs
        hits = [f for f in files if any(glob_match(f, g) for g in globs)]
        if hits:
            read.append((topic, len(hits)))
        else:
            judge.append((topic, meta.get("read_when", "")))
    return read, judge


def inside(root: Path, path: str) -> str:
    try:
        return Path(os.path.normpath(root / path)).relative_to(root).as_posix()
    except ValueError:
        die("--path must stay inside this repository")


def rank_optional(judge: list, query: str) -> list:
    """The optional topics that match the query best, or all of them when no term tells them apart."""
    terms = set(re.findall(r"\w{2,}", query.casefold()))
    hits = [(topic, when, terms.intersection(re.findall(r"\w{2,}", topic.read_text().casefold())))
            for topic, when in judge]
    # Terms shared by every optional topic cannot distinguish them.
    common = set.intersection(*(words for _, _, words in hits)) if hits else set()
    ranked = [(-len(words - common), topic, when) for topic, when, words in hits if words - common]
    if not ranked:
        return judge
    if len(judge) > min(5, len(ranked)):
        print(f"{len(judge) - min(5, len(ranked))} optional topics hidden, omit --query to see all")
    return [(topic, when) for _, topic, when in sorted(ranked)[:5]]


def cmd_route(args: argparse.Namespace) -> None:
    root = repo_root()
    store = require_store(root, args.store)
    files = sorted(set(changed_files(root, args.base, args.head)).union(inside(root, path) for path in args.path))
    read, judge = classify_topics(store, files)
    print(f"store: {store}")
    print(f"changed files: {len(files)}")
    print(f"read: {store / 'core.md'}")
    for topic, n in read:
        print(f"read: {topic}  ({n} changed files match)")
    if args.query:
        judge = rank_optional(judge, args.query)
    for topic, when in judge:
        print(f"maybe: {topic}  read when: {when or 'no read_when set'}")
    if load_rules(store):
        print(f"check: run `lessons.py check --base {args.base}` before review")


# ---------- check ----------

def header_path(raw: str) -> str:
    """Git ends a path that holds a space with a tab, and C-quotes paths with special characters."""
    raw = raw.rstrip("\t")
    if not (len(raw) > 1 and raw[0] == raw[-1] == '"'):
        return raw
    src, out, i = raw[1:-1].encode("utf-8"), bytearray(), 0
    escapes = {ord("a"): 7, ord("b"): 8, ord("f"): 12, ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("v"): 11}
    while i < len(src):
        if src[i] == 92 and i + 1 < len(src):
            nxt = src[i + 1]
            if 48 <= nxt <= 55:
                out.append(int(src[i + 1:i + 4], 8))
                i += 4
                continue
            out.append(escapes.get(nxt, nxt))
            i += 2
            continue
        out.append(src[i])
        i += 1
    return out.decode("utf-8", "replace")


def diff_additions(diff: str) -> list[tuple[str, int, str]]:
    out, current, n, in_header = [], None, 0, False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_header, current = True, None
        elif in_header and line.startswith("+++ "):
            current = None if line == "+++ /dev/null" else header_path(line[4:])
        elif line.startswith("@@"):
            in_header = False
            m = re.search(r"\+(\d+)", line)
            n = int(m.group(1)) if m else 0
        elif line.startswith("+") and current:
            out.append((current, n, line[1:]))
            n += 1
    return out


def untracked_lines(root: Path) -> list[tuple[str, int, str]]:
    out = []
    for path in untracked(root):
        try:
            out += [(path, i, text) for i, text in enumerate((root / path).read_text().splitlines(), 1)]
        except (UnicodeDecodeError, OSError):
            continue
    return out


def added_lines(root: Path, base: str, head: str | None) -> list[tuple[str, int, str]]:
    rng = [f"{base}...{head}"] if head else [git("merge-base", base, "HEAD", cwd=str(root))]
    out = diff_additions(git("diff", "-U0", "--no-color", "--no-prefix", "--no-ext-diff", *rng, cwd=str(root)))
    return out if head else out + untracked_lines(root)


def load_rules(store: Path) -> list:
    path = store / "checks.json"
    return json.loads(path.read_text() or "[]") if path.is_file() else []


def rule_hits(rule: dict, lines: list) -> list:
    try:
        files = re.compile(rule.get("files", ".*"))
        pattern = re.compile(rule["pattern"])
        exclude = re.compile(rule["exclude"]) if rule.get("exclude") else None
    except (KeyError, re.error) as err:
        die(f"bad rule {rule.get('id', '?')} in checks.json: {err}")
    candidates = [(f, n, t) for f, n, t in lines if not f.startswith(".agents/lessons/") and files.search(f)]
    return [(f, n, t) for f, n, t in candidates if pattern.search(t) and not (exclude and exclude.search(t))]


def cmd_check(args: argparse.Namespace) -> None:
    root = repo_root()
    rules = load_rules(require_store(root, args.store))
    if not rules:
        print("lessons.py check: no rules in checks.json")
        return
    lines = added_lines(root, args.base, args.head)
    failed = False
    for rule in rules:
        hits = rule_hits(rule, lines)
        if not hits:
            continue
        level = rule.get("level", "WARN").upper()
        print(f"{level}: {rule.get('id', '?')} {rule.get('title', '')} ({rule.get('lesson', 'no lesson link')})")
        for f, n, t in hits[:20]:
            print(f"  {f}:{n}: {t.strip()[:160]}")
        if len(hits) > 20:
            print(f"  ... {len(hits) - 20} more")
        failed = failed or level == "FAIL"
    if not failed:
        print("lessons.py check: no FAIL hits")
    sys.exit(1 if failed else 0)


# ---------- audit ----------

LINK = re.compile(r"\]\((https?://[^)]+)\)")
SOURCE = re.compile(r"_[A-Z][A-Za-z -]+ · [^_]+_")
SYMBOL = re.compile(r"`([A-Za-z_][A-Za-z0-9_.]{3,})`")


def entries(text: str) -> list[str]:
    body = FRONT.sub("", text)
    out, current = [], None
    for line in body.splitlines():
        if line.startswith("- "):
            if current:
                out.append(current)
            current = line[2:]
        elif current is not None and line.startswith("  ") and line.strip():
            current += " " + line.strip()
        else:
            if current:
                out.append(current)
            current = None
    if current:
        out.append(current)
    return out


def symbol_exists(root: Path, symbol: str, cache: dict) -> bool:
    name = symbol.split(".")[-1].rstrip("()")
    if len(name) < 4 or name in cache:
        return cache.get(name, True)
    proc = subprocess.run(["git", "grep", "-q", "-F", name, "HEAD", "--", ".", ":(exclude).agents/lessons"],
                          cwd=str(root), env=GIT_ENV)
    cache[name] = proc.returncode == 0
    return cache[name]


def evidence_count(item: str) -> int:
    """Distinct evidence: two rounds of one review on different dates count once."""
    sources = {re.sub(r"\s*·\s*\d{4}-\d{2}-\d{2}", "", e) for e in SOURCE.findall(item)}
    return len(set(LINK.findall(item))) + len(sources)


def audit_entry(item: str, fname: str, checks: list, root: Path, cache: dict, report: dict) -> None:
    short = item[:140]
    enforced = "_Enforced:_" in item or any(c.get("id") and c["id"] in item for c in checks)
    evidence = evidence_count(item)
    if evidence >= 2 and not enforced:
        report["promote"].append({"file": fname, "evidence": evidence, "entry": short})
    missing = [sym for sym in SYMBOL.findall(item) if not symbol_exists(root, sym, cache)]
    if missing:
        report["stale"].append({"file": fname, "missing": sorted(set(missing))[:5], "entry": short})


def near_copies(all_entries: list) -> list:
    import difflib
    norm = [(f, re.sub(r"\[[^\]]*\]\([^)]*\)|_[^_]+_", "", e).lower()) for f, e in all_entries]
    pairs = [(norm[i], norm[j]) for i in range(len(norm)) for j in range(i + 1, len(norm))]
    out = []
    for (fa, a), (fb, b) in pairs:
        if min(len(a), len(b)) < 40:
            continue
        ratio = difflib.SequenceMatcher(None, a, b).ratio()
        if ratio >= 0.6:
            out.append({"ratio": round(ratio, 2), "a": f"{fa}: {a[:90]}", "b": f"{fb}: {b[:90]}"})
    return out


def print_audit(report: dict) -> None:
    print(f"store: {report['store']}")
    for f in report["files"]:
        print(f"  {f['file']}: {f['lines']} lines, {f['entries']} entries")
    for key, title in (("over_budget", "over budget"), ("promote", "recurring, not enforced"),
                       ("stale", "symbols not found at HEAD"), ("near_copies", "near copies")):
        if report[key]:
            print(f"{title}: {len(report[key])}")
            for item in report[key][:15]:
                print(f"  {json.dumps(item, ensure_ascii=False)}")


def cmd_audit(args: argparse.Namespace) -> None:
    root = repo_root()
    store = require_store(root, args.store)
    checks = load_rules(store)
    report: dict = {"store": str(store), "files": [], "promote": [], "stale": [], "near_copies": [], "over_budget": []}
    all_entries, cache = [], {}
    for path in [store / "core.md", *topic_files(store)]:
        text = path.read_text()
        lines = len(text.splitlines())
        budget = CORE_BUDGET if path.name == "core.md" else TOPIC_BUDGET
        items = entries(text)
        report["files"].append({"file": path.name, "lines": lines, "entries": len(items)})
        if lines > budget:
            report["over_budget"].append(f"{path.name}: {lines} lines, budget {budget}")
        for item in items:
            all_entries.append((path.name, item))
            audit_entry(item, path.name, checks, root, cache, report)
    report["near_copies"] = near_copies(all_entries)
    report["promote"].sort(key=lambda r: -r["evidence"])
    if args.json:
        print(json.dumps(report, indent=1, ensure_ascii=False))
    else:
        print_audit(report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--store", help="use this store instead of the discovered one")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("where").set_defaults(fn=cmd_where)
    p = sub.add_parser("init")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--repo-local", action="store_true", help="store in <repo>/.agents/lessons")
    g.add_argument("--workspace", help="store in <workspace>/.agents/lessons/<repo>")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("harvest")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--all", action="store_true", help="all GitHub PRs, with resumable local cache")
    p.add_argument("--refresh", action="store_true", help="refresh all cached GitHub PRs")
    source.add_argument("--pr", type=int, action="append")
    source.add_argument("--mine", action="store_true", help="your latest merged PRs")
    source.add_argument("--sessions", action="store_true", help="in-session review rounds from ai-memory")
    p.add_argument("--former-name", help="also read sessions under this verified former GitHub name")
    p.add_argument("--since", help="with --sessions: only rounds on or after YYYY-MM-DD")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--out", help="write JSON here instead of stdout")
    p.set_defaults(fn=cmd_harvest)
    for name, fn in (("route", cmd_route), ("check", cmd_check)):
        p = sub.add_parser(name)
        p.add_argument("--base", default="origin/main")
        p.add_argument("--head")
        if name == "route":
            p.add_argument("--path", action="append", default=[], help="planned repo-relative path")
            p.add_argument("--query", help="rank optional topics by terms in the task")
        p.set_defaults(fn=fn)
    p = sub.add_parser("audit")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_audit)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
