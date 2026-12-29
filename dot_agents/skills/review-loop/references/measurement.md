# Review outcomes

For an owner project with agent-metrics installed, time review from first dispatch through disposition, including retries and fixes. Count concurrent seats as one round and use wall time. Give the same verified cause the same positive integer across all reviewers and rounds. Include each participating provider even with no confirmed findings. Exclude nits, duplicates, unverified claims and unrelated work.

Once merged, pass a private summary on stdin to `agent-metrics --record-review FULL_MERGE_SHA`. Use the actual merge timestamp with offset. Include both current_tier and proposed_tier from the final plan on either route. Omit the pair when unavailable. Example for two independent reviews sharing one finding:

```json
{"tier":"T2","current_tier":"T1","proposed_tier":"T2","merged_at":"2026-12-12T15:00:00Z","seconds":120,"rounds":1,"confirmed":{"claudeAgent":[1,2],"antigravity":[2]}}
```

For a verified change without review use zero rounds, zero seconds and an empty confirmed object. Omit a sample if measurement is missing. Never invent a duration, include text, or record employer work. When a post-merge check actually runs, use `agent-metrics --regression FULL_MERGE_SHA yes` for a confirmed regression or `no` for a verified clean outcome. Silence stays unknown. Recording is diagnostic and never changes merge permission.
