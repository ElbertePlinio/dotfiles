# Run CI on the SSH worker

The controller reads GitHub on this PC. It sends a compressed Git archive to
a disposable Docker container. It does not send Git credentials, use SSH agent
forwarding or publish packages. Use only reviewed code and repositories safe to
copy to the worker. A malicious build can use the network.

The default worker is the managed Boat SSH host. A new job checks Docker before
uploading the archive. If the host is offline, the controller asks
`t3-workers start boat` to resume it within the included plan and verify its SSH key.
It rebuilds missing tool images and the network after a cold start. Cached
results never wake Boat. New image IDs invalidate old results on the next poll.
If the plan refuses the start, check the budget before you retry.

For another Linux worker,
set `DEVLOOP_CI_HOST` to its verified SSH alias in `~/.config/devloop/ci.env`.
Export the same value for manual commands. Install Docker and verify the host key
first. Run `devloop-ci prepare` after switching workers. This creates a CI network
and builds the pinned dependency scanner image.

Enable the timer with `systemctl --user enable --now devloop-ci.timer`.
The controller checks the latest default branch and eligible open PRs every
three minutes after the last run. It runs at most two jobs at a time. The PC
must stay online. This does not backfill intermediate pushes while offline. For switched repositories it sends PR commit
statuses under `devloop-ci`. Inspect `systemctl --user status devloop-ci.service` for failures.

```sh
devloop-ci test OWNER/REPO ci.yml
devloop-ci track OWNER/REPO ci.yml
devloop-ci status
devloop-ci disable OWNER/REPO ci.yml
devloop-ci disable OWNER/REPO ci.yml --apply
devloop-ci rollback --repo OWNER/REPO --apply
```

Test runs the current default branch once. Track adds automatic runs and leaves
GitHub active. Disable checks eligibility first. With `--apply` it tests the
current head and owner PRs again before it changes GitHub. Rollback without
`--apply` previews changes. Use `rollback --all --apply` to restore recorded
workflows before stopping the timer. It also reconciles interrupted switches.

Only reviewed workflow blobs have recipes. A change to the workflow needs a new
review. Keep required checks, releases, signing, OIDC, Windows and ARM on GitHub.
A repository with several workflows needs an exact match for every reviewed file.
The controller checks that the other workflows remain active or have a matching
local record. Each migrated workflow gets a separate PR status. A partial result
cannot replace the nightly gate. If a workflow or a protection changes, review
the difference and restore the affected workflow before relying on GitHub CI.

The coverage job uses Node and Bun together. Reports stay on the controller in
`~/.local/state/devloop-ci/coverage-<revision>.tar.gz`. Use the tested merge tree
for a PR. The worker can supply untrusted content. The controller never unpacks it.
The archive must be smaller than 32 MiB. A failed coverage check still fails CI.

Run `devloop-ci retry OWNER/REPO` for a failed check after fixing a worker.
Failures stay recorded until you retry or change the revision. Restore Actions for contributions from other authors and
rerun their checks there. CI refuses those PRs. For owner PRs it tests the
merge tree and records both revisions locally. The nightly gate requires
the exact default branch commit and still rejects failing GitHub checks.

For a trusted iOS project, use the configured Brontes Mac from the checkout.

```sh
brontes-lab macos doctor
brontes-lab macos build --revision "$(git rev-parse HEAD)" --project App.xcodeproj --scheme App
```

This is an unsigned simulator build. Keep signing credentials off both workers.
