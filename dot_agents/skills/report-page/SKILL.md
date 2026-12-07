---
name: report-page
description: Use in T3 Code before a final reply that holds review findings, a decision or approval that waits on the user, text for the user to paste, or a summary with several parts, to show it as a report page. Also use when a skill says to show a report page.
---

Show the end of a task as one page. The page puts what waits on the user first, then the result, then the details. You write the report as JSON, a script renders it, and the reply after it stays short.

When. Use a page when the final reply would hold findings, a decision or approval that waits on the user, a draft for the user to paste or send, or a summary with three or more parts. Do not use one for a short answer, a question, or a progress update. A skill that builds its own page, such as device-pass, keeps that page.

Steps.

1. Write the report as JSON outside the repo: in the task's board or evidence folder when the project has one, otherwise in the scratchpad. [The schema](references/schema.md) has the format and the layout for each kind of report.
2. Run `python3 -I ~/.agents/skills/report-page/scripts/render.py <report.json>` with the bundled [renderer](scripts/render.py). It checks the JSON, writes `<report>.html` beside it, and prints the path. Fix every error it lists.
3. Show the page by what the session has, as the next paragraph says.
4. Reply with the result in one or two sentences, what waits on the user, and the page path as a link. Do not repeat the page.

Show. With the `html_render` tool, call `html_preview` with the page path, then `html_render` with the path, a short title, and the `contentHeight` from the preview, at most 2000. A thread without full access passes the file's text as `html`, not `path`. Some machines block T3's tool server by policy, so in T3 Code the tools can be absent. Look for them once and do not look for another way to load them. Then run the renderer with `--png`, which also writes `<report>.png`. Put the PNG in the reply with Markdown image syntax and its absolute path, and link the `.html` file, which T3 opens as a working page. The PNG needs Chrome, Chromium, Edge or Brave; set `CHROME` when the browser is not in a usual place. In a terminal, run the renderer with `--text`, print its output, and give the page path.

Content. Put each thing the user must decide or do in `needs`, in the order to do it, with the options and the recommended one. Put every ready-to-paste text, such as a review comment, a reply, a message or a ticket draft, in a `copy` block; the page keeps it exactly and adds a Copy button. Give a card `where` when a file line exists, and set `pr_url` or `source_url` so the line becomes a link. Use `destructive` for a blocker or a failed check, `warning` for should-fix items and gaps, `info` for questions and answers, `primary` for a call the user makes, `success` for done or passing, and `muted` for not run or not checked. Keep the page to what the user acts on. Set `collapsed` on secondary sections, leave out logs, and link the evidence file instead.

Limits. The page is a local file. Do not publish it or send it anywhere. When a question tool ends the task, show the page first, and let the question carry the decision.
