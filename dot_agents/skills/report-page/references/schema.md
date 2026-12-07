The renderer rejects an unknown key, a wrong type and an unknown tone, and lists every problem with its place in the file. Only `title` is required at the top, and each section, card, need and stat needs the keys marked below. Text takes inline Markdown: `` `code` ``, `**bold**`, `*italic*`, `[label](https://...)` and bare links. A `text`, `note` or `summary` value also takes paragraphs, `-` and `1.` lists, and fenced code. A `copy` block is never formatted.

```json
{
  "title": "PR #412 review",
  "subtitle": "`shop-app` · sync queue rewrite · head `a31a9fb`",
  "pr_url": "https://github.com/owner/repo/pull/412",
  "source_url": "https://github.com/owner/repo/blob/<sha>",
  "verdict": {"label": "Approve with suggestions", "tone": "success"},
  "summary": "One or two sentences with the result.",
  "needs": [{
    "title": "Post the three comments?",
    "text": "What the user should know before the choice.",
    "options": ["Post nothing", {"label": "Post all three", "reply": "Post all three comments."}],
    "recommended": 1,
    "copy": [{"label": "Message for the designer", "text": "Raw text."}]
  }],
  "stats": [
    {"label": "CI", "value": "All pass", "tone": "success", "note": "12 checks"},
    {"label": "Criteria", "progress": [8, 9], "tone": "info"}
  ],
  "facts": [
    {"label": "Head", "value": "a31a9fb721", "copy": true},
    {"label": "Ticket", "value": "SHOP-142", "link": "https://...", "tone": "info"}
  ],
  "sections": [
    {
      "title": "Findings",
      "note": "One line under the heading.",
      "collapsed": false,
      "count": true,
      "empty": "Text when items is empty.",
      "items": [{
        "n": 1,
        "title": "Short title",
        "tag": "Blocker",
        "tone": "destructive",
        "where": "lib/sync/queue.dart:118",
        "link": "https://... (only when pr_url or source_url cannot build it)",
        "meta": ["Sol: Blocker", "AC 3"],
        "text": "Body text without a label.",
        "fields": [{"label": "Why", "text": "The evidence."}],
        "code": [{"label": "Suggested change", "lang": "diff", "text": "-old\n+new"}],
        "images": [{"src": "/abs/path/shot.png", "caption": "After"}],
        "copy": [{"label": "Comment", "text": "Raw text for the user to paste."}],
        "collapsed": false
      }]
    },
    {"title": "What ran", "steps": [{"label": "Checks", "tone": "success", "note": "All pass."}]},
    {"title": "Matrix", "table": {"columns": ["#", "Item", "Status"], "rows": [["1", "Text", {"text": "ok", "tone": "success"}]]}},
    {"title": "Notes", "collapsed": true, "list": [{"label": "CI", "text": "All pass.", "tone": "success"}, "A plain line."]},
    {"title": "Screens", "images": [{"src": "shots/home.png", "caption": "Home"}]},
    {"title": "Why", "text": "A few paragraphs of prose."}
  ]
}
```

Required keys: `title` on the report, a section, a card and a need; `label` on a stat, a step, a fact and an option object; `value` on a fact; `value` or `progress` on a stat; `text` on a field, a `copy` block, a `code` block and a list object; `src` on an image; `columns` and `rows` on a table.

Top of the page. `verdict` is the one-word outcome beside the title. `summary` is the result in one or two sentences. `needs` is the block the user reads first: each need is one decision or action, `options` are the answers, and `recommended` is the position of your pick, from 0. A click on an option copies its `reply`, or its label, so the user can paste the answer. `stats` are the numbers at a glance; `progress` is `[done, total]` and draws a bar. `facts` are short pairs such as branch, head and ticket; `copy` makes the value copy on a click.

Sections. A section holds any of `items`, `steps`, `table`, `list`, `images`, `facts` and `text`. The heading folds the section, and `collapsed` starts it folded. A section with `items` shows the card count and, when the cards mix tags, a count per tag; `"count": false` hides both. A card with `collapsed` shows only its title row until the user opens it.

Links and files. With `pr_url`, a `where` of `path:line` opens that line in the GitHub PR diff. Without it, `source_url` plus the path opens the file line. An image `src` is a local file: an absolute path or a path beside the JSON. Download a web image first. The renderer puts each image inside the page, at most 8 MB each, so the page works in every viewer and with no network. A card with a `link` and no `where` shows the link itself.

Layouts. Use the one that fits, and keep the section names.

A review of someone's change: `verdict`; `needs` for whether to post and approve; `stats` for CI and one count per finding kind; a Findings section with one card per finding, the evidence in a Why field and the comment in `copy`; one Summary comment card with `"count": false`; then collapsed Notes for media, second opinion, already raised and not checked.

Answers to review comments on my own change: `needs` for the plan approval and each product call; `stats` for CI, the number of points and one count per verdict; a Points section with fixes first, `where` and `link` to the thread, the reviewer in `meta`, Point, Check and Plan as fields, and the reply draft in `copy`; then Notes.

Work that shipped or is ready to merge: `verdict` such as Merged or Ready to merge; `needs` only when something waits, such as the merge itself; `facts` for the PR, branch, head and merge commit; a What changed section as a list; a Proof section as steps or as cards with images; a Review section with the reviewer, rounds, and the fixed and declined findings; a Decisions section for each choice made for the user; then Follow-ups.

A review loop or council record: `stats` for rounds and the verdict per reviewer; a Findings section with one card per ledger id, the severity as the tag, and the outcome in `meta`; a Scores table for a council; a Disputed section with both sides when something stays open.

An investigation or a status summary: `summary` with the answer; `needs` for the next decision; a Findings or Causes section as cards with `where`; a Timeline section as steps; then what was not checked.
