Lesson store format.

Location. `lessons.py where` finds the store. It first looks for `<repo>/.agents/lessons/core.md`. Use that place for repos you own: the lessons ship with the code, every harness and cloud agent reads them, and changes go through PRs. Then it looks for `<ancestor>/.agents/lessons/<repo>/core.md`, from the repo or its main checkout up to `$HOME`. Use that place for team and client repos where you must not commit agent files. The store then sits in the workspace folder, next to its other notes. `<repo>` is the repo name from `origin`, so worktrees under `~/Projects/.worktrees/` find the same store.

Files. The store holds these files:

```
.agents/lessons/
  core.md         always read: topic table, rules for almost any change, known false positives
  <topic>.md      read when route lists it
  checks.json     grep rules for check
  .gitignore      ignores .harvest/
  .harvest/       raw harvest JSON; never committed, never copied out of a client workspace
  _archive/       retired lessons, kept for history, never loaded
```

Budgets. `core.md` holds up to 150 lines and each topic file up to 200 lines. Over budget means merge, cut or archive. It never means a new file for the overflow.

Topic files. Each topic file starts with frontmatter:

```markdown
---
read_when: writes or changes tests
paths:
  - "**/test/**"
  - "**/*_test.dart"
  - "**/*.test.ts"
---

# Testing

- <entry>
```

`paths` are globs over repo-relative paths. `*` and `?` stay inside one folder, and `**` crosses folders. `route` lists a topic as `read` when a changed file matches it. Otherwise it lists the topic as `maybe`, with its `read_when`. Decide each `maybe` from the change. Add one row per topic to the table in `core.md`.

Entries. Write one bullet per lesson. Continuation lines indent two spaces.

```markdown
- <rule in 1 to 3 sentences, with exact symbols, paths and commands>. _Why:_ <one clause>.
  [PR #12 · @reviewer · 2026-12-10](<comment url>)
```

Evidence. A forge comment is a link: `[PR #n · @who · YYYY-MM-DD](<url>)`. An in-session review is `_Sol review · <branch or PR> · YYYY-MM-DD_`, and Neon review, Fable review, Opus review and Council use the same form. Other sources are `_User · <date>_`, `_QA · <date>_` and `_Device pass · <date>_`. A recurrence adds its evidence to the same entry. `audit` counts distinct evidence items as the recurrence count, so two rounds of one review count once. An entry that a check or linter enforces ends with `_Enforced:_ <check id or lint rule>`. A rule that no tool can catch ends with `_Enforced:_ review`. `audit` skips both.

False positives. A known false positive goes under `## Known false positives` in `core.md` or in the topic file:

```markdown
- `<pattern>` is correct here: <evidence, a file:line, test or rule>. Reviewers flag it as <claim>.
  _Sol review · fix-auth · 2026-12-01_; [PR #40 · coderabbitai · 2026-12-08](<url>)
```

Content. Write rules, not stories. Leave out names of customers, sites and people outside the review, and leave out secrets. Reviewer handles appear only in evidence.

Checks. `checks.json` holds a list of grep rules:

```json
[
  {
    "id": "no-flavor-check",
    "level": "FAIL",
    "title": "locale or flavor check in new code",
    "files": "^lib/",
    "pattern": "flavor\\.is(Us|Uk)\\b",
    "exclude": "",
    "lesson": "core.md#rules-for-almost-any-change"
  }
]
```

`files`, `pattern` and `exclude` are Python regexes. `files` matches the repo-relative path. `pattern` and `exclude` match one added line. `FAIL` exits 1. `WARN` needs a look, and a hit may stay when the PR says why. Without `--head`, `check` reads the diff from the merge base to the working tree, plus every untracked file in full. A stray untracked file can therefore cause hits. Test a new rule on a diff that breaks it and on one that does not. When the repo's linter can express the rule, add a lint rule in the repo instead, because it also runs in CI and in the editor. Use `checks.json` where you cannot change the lint config, and for rules a linter cannot express.
