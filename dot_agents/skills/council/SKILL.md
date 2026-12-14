---
name: council
description: Use when the user says "council", when kickoff or full-send meets a high-risk change, or for a design choice with lasting cost.
metadata:
  origin: Idea from t3dotgg/tstack council (MIT, Copyright (c) 2026 Theo Browne), rewritten for this setup.
---

Use independent reviewers for sensitive work, explicit council requests or hard-to-reverse design decisions. A request for a design assessment does not authorize edits. Follow applicable repository limits.

Members. Plan one author family per sensitive scope before delegation. Identify actual authors before review. Coordination alone is not authorship. Exclude all authors and their families, including Astra with Sol, Fable with Opus and Neon with Argon. For mixed authorship, split only independently verifiable changes. Record each exclusion. Never fill an excluded seat with a relative.

Run eligible seats independently in parallel at high effort. GPT-6.3 Astra checks architecture and invariants. Fable 5.2 checks intent and consequences. Gemini 4 Neon checks regression scenarios and performance. Assign every required angle to an eligible reviewer. A sensitive change needs two independent families. If coverage is missing, report it and withhold approval. Explicit reviewer requests take precedence within independence limits. Never silently substitute a requested reviewer. When allowed, use Opus for unavailable Fable or Argon for unavailable Neon. Recheck family eligibility, tool access and included allowance. Never use paid overflow.

Route. Use the selected model's supported read-only route. In T3 check orchestrator_capabilities and the provider's effort setting. Use native agents where supported and a fresh delegate_task for each cross-provider round. Keep task IDs and collect settled results. Outside T3 use native Codex for Astra, the Claude reviewer for Fable and Antigravity in plan mode for Neon. Do not swap Astra for Sol when changing environments.

Brief. Give each delegate the request, the requirements, the exact diff or design, and the validation evidence. Do not give the author's rationale or another delegate's answer. Keep their work read-only, and tell them not to start subagents. For a code review, ask for findings with file, line, severity, and a concrete failure scenario, with the inputs or state and the wrong result, plus a score out of 10. A finding without a concrete scenario counts as a nit. Tell code-review delegates not to deduct points for missing permanent tests on narrow fixes, UI polish, or exotic edges when the author provides verification proof, and to flag low-value or redundant new tests in the diff. For a design question, ask for a recommendation with its trade-offs and the main risk.

Decide. Check each concrete finding against the current code and evidence. Scores never decide approval. Wait for readers before editing their checkout. Fix valid blockers, rerun affected checks and review only changed behavior and unresolved objections. Stop at approval or after three rounds. Keep unresolved risks open. Do not repeat reviews for nits. For a disputed product decision, present the alternatives and evidence to the user.

Record. When the work ends in a PR in a project where your global instructions allow model names, edit its description and add this block at the end. Elsewhere, never put it in the PR. Write `no score` where a delegate gave none, `not run` where a seat skipped the round, and never invent one. Record a fallback's scores under the model that gave them.

```markdown
Council review, <N> rounds:

| Delegate | Round 1 | Round 2 |
| --- | --- | --- |
| GPT-6.3 Astra | 7/10 | 9/10 |
```

Without a PR, or where the PR may not hold it, put the same table in the final reply. In T3 Code, show the result with the report-page skill: the score table, one card per finding, and both sides of each disputed point.
