# Run CI on the SSH worker

The controller reads GitHub on this PC. It sends a compressed Git archive to
a disposable Docker container. It does not send Git credentials, use SSH agent
forwarding or publish packages. Use only reviewed code and repositories safe to
copy to the worker. A malicious build can use the network.

The default worker is the managed Boat SSH host. A new job checks Docker before
uploading the archive. If the host is offline, the controller asks
`t3-workers start boat` to resume it within the included plan and verify its SSH key.
It rebuilds missing tool images and the network after a cold start. Cached
results never wake Boat. While it cannot start, a poll prints one line for all the
waiting checks and does not fetch their code. New image IDs invalidate old results on the next poll.
If the plan refuses the start, check the budget before you retry.

For another Linux worker,
set `DEVLOOP_CI_HOST` to its verified SSH alias in `~/.config/devloop/ci.env`.
Export the same value for manual commands. Install Docker and verify the host key
first. Run `devloop-ci prepare` after switching workers. This creates a CI network
and builds the scanner, Rust and Node coverage images.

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
default branch and refuses to switch while a matching PR is open. Rollback without
`--apply` previews changes. Use `rollback --all --apply` to restore recorded
workflows before stopping the timer. It also reconciles interrupted switches.

Only reviewed workflow blobs have recipes. A change to the workflow needs a new
review. Keep required checks, releases, signing, OIDC, Windows and ARM on GitHub.
A repository with several workflows needs an exact match for every reviewed file.
The controller checks that the other workflows remain active or have a matching
local record. Each migrated workflow gets a separate PR status. A partial result
cannot replace the nightly gate. If a workflow or a protection changes, review
the difference. Rollback with `--repo` restores every managed workflow in the
repository. A nightly needs each local result and, for a partial migration,
a successful GitHub check. A timeout or failed local result blocks installation.

The coverage job uses Node and Bun together. Reports stay on the controller in
`~/.local/state/devloop-ci/coverage-<revision>.tar.gz`. Use the tested merge tree
for a PR. Run `devloop-ci status` to see the tree and available report path,
including a report from a failed test. The controller keeps the newest 20
archives plus current reports for main and open PRs. The worker can supply
untrusted content. The controller never unpacks it.
The archive must be smaller than 32 MiB. A failed coverage check still fails CI.

Run `devloop-ci retry OWNER/REPO` for a failed check after fixing a worker.
Failures stay recorded until you retry or change the revision. A PR check that
waits for Boat stays `pending` on GitHub and a later poll finishes it. Pending
never passes the nightly gate. Restore Actions for contributions from other authors and
rerun their checks there. CI refuses those PRs. For owner PRs it tests the
merge tree and records both revisions locally. The coverage workflow also tests
owner PRs into `develop` against its latest commit. Its push trigger covers only
`main`. Restore GitHub before testing other bases. The nightly gate requires
the exact default branch commit and still rejects failing GitHub checks.

For a trusted iOS project, use the configured Brontes Mac from the checkout.

```sh
brontes-lab macos doctor
brontes-lab macos build --revision "$(git rev-parse HEAD)" --project App.xcodeproj --scheme App
```

This is an unsigned simulator build. Keep signing credentials off both workers.

The Linux gallery, starter and Flutter checks prepare tool images on first use.
The cache key includes the SSH host and the complete installation recipe.
It takes several minutes to install GTK and Flutter on an empty worker.
A worker with limited disk space needs room for both images and two builds.
The controller keeps the image IDs outside the checkout. A missing image is
rebuilt when a new job needs it. The images contain tools only.

The gallery runs its web and GTK checks separately. Each starter target also
gets a fresh container. Flutter projects must pin 3.47.7. Review the SDK
commit and the workflow before updating that version. The web starter uses
the package registry when the pinned version exists. Otherwise it checks the
version and packs the local package. The controller never publishes it.

These jobs check every new default revision and eligible PR, including changes
outside the original path filters. The first failure stops that workflow.
A successful starter result requires all five checks. Keep the main CI and
publish workflows active. Use the repository rollback to restore all its
managed checks together.

## Alerts for a broken default branch

`devloop-alert` runs every three minutes and starts a T3 thread when a default
branch breaks. It reads the verdicts above and the latest GitHub push run of each
workflow. A check that waits for Boat shows `waiting` in `devloop-ci status` and
sends nothing. GitHub jobs that never started, for example over billing, send
nothing either. Each failure is sent once, and again when a rerun fails.

The message carries only the repository, workflow, revision and run number. The
thread reads the logs itself and only reports. It uses the local `t3` command, so
it needs no public address and works when a VPN blocks T3 Connect. Without
`~/.config/devloop/alert.json` nothing runs. `project` is a T3 project folder.

```json
{"project": "/home/USER/.t3/scratch", "repos": ["OWNER/REPO"]}
```

Preview with `devloop-alert --dry-run`. Turn it on with
`systemctl --user enable --now devloop-alert.timer`, and off with `disable --now`.

## PickDeck

`app.yml` runs on the enrolled Brontes Mac, the macOS VM in Grok Bot. The
controller wakes it, checks its Tailscale node ID and tag, and sends the archive
over Tailscale SSH. If the Mac is unavailable the job runs on Boat. A failed
test never falls back. The Mac skips the tests that need Linux, so `check.yml`
runs those files in its Boat container after `tools/check.sh --ci`. Both results
are needed for full coverage.

Each poll queues `check.yml` before every other workflow, so it usually gets Boat first.

Track the two workflows in shadow mode. The result of each owner PR covers its
merge with the current base, so it can stand in for a GitHub run that billing
refused. The release process still reads GitHub Actions, so `disable` refuses
this repository. Review the recipe when a workflow or `app/.fvmrc` changes. If
Boat is off and over its daily pace, the next poll tries again. A run cut off
halfway needs `devloop-ci retry`.

## Shared package updates

`devloop-packages` keeps one update PR open per app when `ui_tokens`, `cli_ui`
or `flutter_brand` gets a new version on the platform default branch. It covers
Brontes, Lalia, Talanton and PickDeck. A user timer runs it every six hours,
except in game mode.

```sh
devloop-packages preview [APP]
devloop-packages sync [APP]
devloop-packages status
```

Preview prints the PR text and diff without pushing. Merge the PR yourself. Close
it without merging to decline those versions. A push by anyone else to its branch
stops that app. Records and temporary checkouts live in
`~/.local/state/devloop/packages/`.
