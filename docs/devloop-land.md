# devloop-land — Fire-and-Forget Landing Engine

`devloop-land` replaces long agent-held merge locks (`merge_window.py`) with a persistent, SQLite-backed sole-writer daemon that separates agent work from integration latency.

## Architecture

Agents finish a change, run the focused checks, inspect `devloop-land plan`, collect independent review when required and execute `devloop-land submit` with the matching evidence. The command pushes an immutable candidate ref (`refs/land/<id>`) to the remote, records the intent in `~/.local/state/devloop-land/state.db`, and exits immediately.

Two integration adapters share one hash-chained ledger (`~/.local/state/devloop-land/ledger.jsonl`) and one mechanical policy engine:

- **`direct-cas` (Personal private repos, T0/T1):** Composes strictly linear commits (`git merge-tree` + `git commit-tree`, no merge commits) on top of live `origin/main`, runs `devloop-ci test-ref` across configured Boat/Mac workers, and lands atomically with `--force-with-lease=refs/heads/<base>:<expected-base>`.
- **`envelope-mq` (Pickforge public repos, T2, and external PRs):** Opens or adopts a minimal PR envelope and hands it off to GitHub Native Merge Queue (`gh pr merge --auto`), monitoring via cheap API checks with zero LLM babysitting.

## Mechanical Invariants

- **Deterministic tier classification:** Computed from changed paths. Agents may escalate (`--tier T2`), never downgrade.
- **Core solo (`B=1`):** Changes touching `.github/workflows/**`, lockfiles, `design-system.json`, OpenAPI specs, or migrations always land solo.
- **Migration uniqueness:** Rejects duplicate numeric migration prefixes on composition before push.
- **Zero-work & platform guards:** Rejects missing workflows, `skipped` results, 0-test runs, and Linux fallback (`mac_fallback`) on diffs touching `macos/` or `ios/`.
- **Adaptive batching & Speculative-3:**
  - Rolling failure rate `p < 10%`: batches up to 3 independent items with fail-closed `O(log N)` bisect.
  - `10% <= p < 22%` and Boat burn `< 40%`: Zuul-style Speculative-3 across 3 Boat VMs (`C1`, `C1+C2`, `C1+C2+C3`) — lands the longest green prefix with zero bisect stall.
  - `p >= 22%`: circuit-breaker drops to `B=1` serial.
- **Safe Tier-2 promotion (`devloop` & `devloop-release`):** Nightly installs follow verified green receipts (`devloop-land green <repo> <sha>`), never raw unverified `main`. Tier-2 failures auto-revert safe T0/T1 code commits and freeze the lane on T2/state commits.
- **Release isolation:** `release/*` and `devloop-release*` branches are rejected; `devloop-release` remains owner-only.

## Review and proof

Risk tiers control review depth. The numbered CI stages below are separate. Follow the [admission procedure](../dot_agents/skills/review-loop/references/admission.md) from a clean branch. Plan prints the effective decision without submitting or running configured commands. Always supply the assessed tier. Paths cannot establish intent.

- The default `review_policy` is `shadow`. Compare `current_tier` and `proposed_tier` on the same paths. The higher floor applies, including for database files, sensitive file names and code inside presentation directories. Inspect discrepancies and retained owner holds before opting in.
- An owner can explicitly set `review_policy` to `evidence` per repository. Informational Markdown notes under the lesson store then require at least T1 and keep manual owner integration. Changes to permissions, executable checks, policy or other sensitive behavior still require T2. Keep `t0_review` at `single` until the owner opts into `mechanical-only` with sufficient coverage. To undo a trial, restore shadow and single before the next submission. Drain or reconcile in-flight items separately.
- Configure `proof_commands` locally with a nonempty list of trusted argument arrays for each enrolled project. For example, a Python project might use `[["python3", "-IB", "tests/behavior.py"]]`. Use meaningful tests that fail when no cases run. Do not supply credentials or run untrusted changes. On submit, including dry-run, each command runs in the clean checkout with a 30-minute timeout. The queue stores the base and head, recipe digest and passed step count. The owner chooses coverage. Exit status cannot establish test quality.
- The old self-reported receipt is retired. Each run is checked against the completed local projection, provider and final verdict for the repository, merge base, candidate and tier. Only declared authors can be excluded automatically. The lead must verify actual authorship, all objections and evidence. No raw conversation or command output enters the ledger. Missing proof, stale verdicts and unsupported providers stop admission. Use the documented PR window before submission when the machine lacks a supported proof or review route. Never silently drop coverage.
- Queue readiness also requires an active timer. The configuration skeleton below omits project-specific commands and cannot admit candidates until these are provisioned. Installing these scripts never enables a timer.

## Configuration (`~/.config/devloop/land.json`)

```json
{
  "repos": {
    "ElbertePlinio/pickdeck": {
      "mode": "direct-cas",
      "base": "main",
      "checkout": "~/Projects/Personal/pickdeck",
      "tier1_workflows": ["check.yml"],
      "tier2_workflows": ["app.yml"],
      "t0_review": "single",
      "max_batch": 3,
      "auto_revert_tier2": true
    },
    "pickforge/pickforge-platform": {
      "mode": "envelope-mq",
      "base": "main",
      "checkout": "~/Projects/Pickforge/pickforge-platform"
    }
  }
}
```

## Operations & Rollback

```sh
devloop-land init
devloop-land simulate --seeds 1000
devloop-land drain --repo ElbertePlinio/pickdeck --observe
systemctl --user enable --now devloop-land.timer

# Nightly Perf Demon (optional, deferred in modo-jogo and when Boat headroom < 50%)
systemctl --user enable --now devloop-perf-demon.timer

# Instant rollback to legacy merge_window.py
systemctl --user disable --now devloop-land.timer
devloop-land pause ElbertePlinio/pickdeck --reason "manual rollback"
```
