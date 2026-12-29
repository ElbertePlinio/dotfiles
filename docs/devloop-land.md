# devloop-land — Fire-and-Forget Landing Engine

`devloop-land` replaces long agent-held merge locks (`merge_window.py`) with a persistent, SQLite-backed sole-writer daemon that separates agent work from integration latency.

## Architecture

Agents (or trusted collaborators) finish a change, run fast local Tier-0 checks, and execute `devloop-land submit`. The command pushes an immutable candidate ref (`refs/land/<id>`) to the remote, records the intent in `~/.local/state/devloop-land/state.db`, and exits immediately.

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
