Read this before you launch a lead, worker or reviewer. An explicit request for a lead, worker, effort or reviewer wins for that role.

Routes. Only for my Personal or Pickforge projects with permitted personal accounts, run `agent-route JOB --project ROOT` for the modelSelection before launch. For workers add `--child --lead openai|anthropic|google`. Prefer capable workers from the lead's family, within capacity, for execution only. Use `--skip NAME` for ineligible routes. Without agent-route, choose by fit. Continue work in place, and never launch an agent to read status.

Jobs and effort. Use low for triage (short extraction that can be checked) and bounded (known fixes). Use high for diagnose (hard failures) and critical (interacting T2 risks). Use medium for the rest: research for synthesis, visual for design and code for builds. Use xhigh only after a verified gap at high. A tool error is not a reason to raise effort. Keep fast mode off.

Providers. Use T3 first, with Codex for OpenAI, Claude Code for Anthropic and Antigravity for Gemini. Use other routes and runtimeMode only on request. Use Luna only for OpenAI-led triage. Use Fable only by request or for consequential judgment. Check tools and effort through T3 orchestrator_capabilities or the native catalog. Ask before you substitute a route after a failed dispatch.

Quota. Use only providers the project permits, and respect account boundaries and included usage. Never switch accounts or buy overflow. Reserve 20% of the weekly allowance for T2 until the last day. If usage is unknown, work serially.

Handoff. Give each worker the goal, scope, files and checks. Authors test their own work. The lead integrates and verifies each result. Filter logs, keep context small and compact handoffs past 120K. Compare accepted outcomes, retries and time, excluding diagnostics.

Review. Send reviewers the original spec verbatim. Exclude every author family. Coordination alone is not authorship.

No fixed roles. Launch a general agent with the model, effort, access and brief the job needs. Do not create predefined agents such as a backend reviewer or an xhigh reviewer.
