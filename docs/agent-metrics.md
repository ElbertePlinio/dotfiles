# Delivery indicators

Run `agent-metrics` for the last seven complete days in São Paulo and the seven before them.
Use `agent-metrics --json` for counts and median seconds. A missing duration means no sample.
Results reflect the local T3 database on the reporting machine. No network, model, bot or closing report is involved.

A delivery is a distinct merged GitHub PR by the owner in ElbertePlinio or Pickforge, linked before merge.
The first creation link takes priority over ordinary links. Inherited links and release branches are excluded.
The lead is the most recent root run at link time, even when a child created the PR.
Only Personal, Pickforge and T3 scratch roots and the three personal provider instances qualify.
This estimates leadership. It cannot measure token spend, user satisfaction or work with no PR.
Work missing from local projections is outside the sample. This includes merges that T3 has not refreshed.

Elapsed time includes waiting. The first root run to merge is a proxy for the full cycle.
It requires a single distinct PR in the conversation at the cutoff and personal runs through the link.
A later PR can change eligibility in subsequent snapshots. The link-to-merge median covers all counted deliveries.
Both intervals use the merge date. A shorter interval can reflect a different mix of tasks.

One resolved native input request with answers counts once on its response date, even with several questions.
This includes ongoing work. Permission prompts, ordinary chat messages, child requests and cancelled requests do not count.
A reply does not establish that a human intervened personally. Compare volume alongside replies.

## Local operation

The Linux timer is opt-in on one machine. After applying the executable and units with chezmoi, run
`systemctl --user daemon-reload`, `systemctl --user enable --now agent-metrics.timer` and
`systemctl --user start agent-metrics.service`. It refreshes at 08:05 São Paulo time.
A missed run fires on the next user session. It writes the current summary, without backfilling skipped dates.

Read `~/.local/state/agent-metrics/latest.md` or ask the agent to read it.
Each run also writes a dated aggregate JSON in the same private directory. A same-day rerun replaces it.
Files contain no thread identifiers, repository names, messages or answer contents.
The date is the exclusive cutoff. Check it before relying on cached data.
If the database is missing or a query fails, the previous summary stays in place.
An invalid run timestamp excludes the affected conversation from attribution.
Inspect `systemctl --user status agent-metrics.service` and run `agent-metrics` to check the database.
Use `agent-metrics --save` to check write access and refresh the files. Each file is replaced atomically.
To stop collection, run `systemctl --user disable --now agent-metrics.timer`. Snapshots stay local.

Run `python3 -IB scripts/test-agent-metrics.py` to check the projection contract using a disposable WAL database.

## Review outcomes

[Record one sample per integrated revision](../dot_agents/skills/review-loop/references/measurement.md) on the owner machine. These optional observations have their own coverage and can include authorized queue integrations without a PR. The existing delivery count still comes from linked PRs. Review time is elapsed time including fixes. Medians exclude changes without review. Each extra round counts once even when several reviewers work concurrently.

Use `agent-metrics --json` for the number of samples, rounds, unique confirmed causes and findings exclusive to each reviewer family by risk tier. Use the same numeric identifier for duplicate reports. Only explicitly checked post-merge outcomes enter the regression denominator. Attribute later observations to the original merge week. Missing measurements stay unknown. The comparison counts group observed current and proposed tiers on both delivery routes. Late observations stay in the local record, but only merges within the two reporting weeks appear in the aggregate. These data cannot establish causation or savings.

Summary files retain only counts, time, tier, merge date and observed outcome, keyed locally by full merge SHA. They contain no free text, project paths or conversation IDs. Repeating the same observation is idempotent. A conflicting sample or attempted reversal of a confirmed regression fails. Stop recording to opt out. Existing snapshots remain readable.
