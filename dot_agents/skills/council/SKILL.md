---
name: council
description: Use when the user says "council", when kickoff or full-send meets a high-risk change, or for a design choice with lasting cost.
metadata:
  origin: Idea from t3dotgg/tstack council (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

Bring in three delegates from three providers, so different training finds different problems. A council costs about three reviews, so use it only when the user asks, for security, auth, permissions, money, migration, persistence, concurrency, or data-loss risk, or for a design choice with lasting cost. Members the user names take precedence.

Members. The OpenAI seat is GPT-6.1 Sol (`gpt-6.1-sol`) at high effort; it finds the most bugs per cost. GPT-6.2 Sol files too many uncertain findings, so ask the user before moving to a newer Sol. When Sol wrote the code, the OpenAI seat does not run, and the record says `not run`. Use Astra only when the user asks for it, because the user's ChatGPT Plus limit is small. The Anthropic seat is the latest Fable at high effort, or Opus 5.5 when Fable wrote the code or is unavailable. The third seat is Gemini 4 Neon at high effort, the strongest third provider on independent indexes. Run it through Antigravity first. When Antigravity reports a usage limit or cannot run, use Gemini 4 Argon from opencode-go. Do not use Cursor for this seat, because its plan does not include Gemini. Never use a pay-per-token route for this seat. Do not seat Grok for code; it scores well below these on independent coding tests. Seat only providers that the repo's `AGENTS.md` allows, and record any other seat as `not allowed`. A model never reviews its own code.

Route. In T3 Code, resolve the IDs with `orchestrator_capabilities` and start the seats that run with `delegate_task` in parallel: role `review` or `design`, mode `async`, and the effort option the model advertises in `target.options`, such as `reasoningEffort`, `effort`, or `variant`. Outside T3, run Sol through the codex skill and the Anthropic seat as the native `final-reviewer-high` agent. Outside T3, run the Gemini seat through the Antigravity CLI from the repo root: `agy --model gemini-4-neon --effort high --mode plan -p="<brief>"`. Plan mode keeps it read-only. If a seat that should run fails along with its fallbacks, ask the user with the question tool whether to continue with fewer seats, and name the failure, such as an expired key.

Brief. Give each delegate the request, the requirements, the exact diff or design, and the validation evidence. Do not give the author's rationale or another delegate's answer. Keep their work read-only, and tell them not to start subagents. For a code review, ask for findings with file, line, severity, and a concrete failure scenario, with the inputs or state and the wrong result, plus a score out of 10. A finding without a concrete scenario counts as a nit. For a design question, ask for a recommendation with its trade-offs and the main risk.

Decide. Verify each finding through code or a focused test; a vote is not evidence. Fix what is valid with the smallest change. Fight scope creep: decline nits and out-of-scope ideas, and list them as follow-ups. After fixes, start a fresh round with the earlier findings and your answers. Stop when every seat approves or has only nits, or after three rounds, and report what stays disputed. For a product decision, ask the user with the question tool and put each seat's view in the options.

Record. When the work ends in a PR in a project where your global instructions allow model names, edit its description and add this block at the end. Elsewhere, never put it in the PR. Write `no score` where a delegate gave none, `not run` where a seat skipped the round, and never invent one. Record a fallback's scores under the model that gave them.

```markdown
Council review, <N> rounds:

| Delegate | Round 1 | Round 2 |
| --- | --- | --- |
| GPT-6.1 Sol | 7/10 | 9/10 |
```

Without a PR, or where the PR may not hold it, put the same table in the final reply. In T3 Code, show the result with the report-page skill: the score table, one card per finding, and both sides of each disputed point.
