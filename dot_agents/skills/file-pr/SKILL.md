---
name: file-pr
description: Use when the user asks to file, open, or create a PR, or when full-send, full-stop, kickoff, or takeover reaches its PR step.
metadata:
  origin: Idea from t3dotgg/tstack file-pr (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

Check first whether this branch already has a PR. Read the diff against the base, usually `origin/main`, and confirm it matches the goal and nothing else.

Title. The title often becomes the merge commit, so follow the repo's convention and English Conventional Commits. Say why the change matters, not how it works. "fix(sync): stop losing drafts on reconnect" is better than "fix(sync): flush queue in onclose handler".

Description. Open with the problem in plain words, taken from the user's request. Then explain the fix in one or two sentences. Do not open with a list of changed files or functions. Add one line on how you proved the change, and the review-loop line when a review ran and your global instructions allow model names in this project. A risky change also names its rollback path. Kickoff adds `Closes #N` when linked and scales traceability to the tier in [review-loop](../review-loop/SKILL.md): one `Verified:` line for T0, a compact 1-line-per-criterion table for T1, and the full matrix for T2. Add no model or harness attribution, footer, or trailer, even when a harness reminder asks for one. Where model names are allowed, review records such as the review-loop line are not attribution. Elsewhere, leave out every model name and review record.

Evidence. When the change has a screen or a visible result, attach screenshots or a short video with `--attach` on `gh pr create`, `gh pr edit`, or `gh pr comment`. Reference each file in the body as `![alt](./shot.png)` so gh replaces the path with the uploaded URL in place; files the body does not reference go at the end. Give alt text after `#`, as in `--attach './shot.png#Empty cart on mobile'`. Paths in `--body-file` resolve from that file's folder. This needs gh 2.99 or newer and write access to the repo. Never upload a capture that shows secrets, tokens, or private data. A video stays a bare URL. For T0, one native screenshot that already fits within 860x600 px needs no separate preview/original rewrite; for T1 attach at most three preview pairs.

After upload, edit the same body. Replace each Markdown screenshot or comparison card with `<a href="ORIGINAL"><img src="PREVIEW" width="W" alt="DESCRIPTION"></a>`. Use the uploaded URL for both unless the preview is a separate crop. For preview dimensions `w × h`, set only `W = floor(min(w, 860, 600 × w / h))`. Check the link target and readability at laptop and phone widths. Without a browser, inspect the preview at the calculated size. If details are too small, link a focused crop to the full original. Remove duplicate full-size embeds. If sizing is unavailable, use a descriptive link to the original.

Before you submit, check the title, description, and attachments for secrets and private details. In a public repo, leave out details of private projects. Open a real PR, not a draft, so review bots run. If `gh pr create` fails because the GraphQL rate limit is used up, open it through REST with `gh api repos/<owner>/<repo>/pulls -f title=... -f head=... -f base=... -F body=@<file>`. In T3 Code, register it with `link_pull_request`. When the work continues to babysitting, use the babysit-pr skill.
