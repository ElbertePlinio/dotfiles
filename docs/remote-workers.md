# Remote workers

`t3-workers` shows which linked machines can take heavy work and routes that work.
Threads stay on this PC. Only builds, tests and separate delegates run on a worker.
It starts a Boat machine only inside the included plan and the daily pace. It never pays for one.

Run `t3-workers status` for this PC and every worker. Add `--probe` to check SSH, CPU, RAM and disk.
A worker is ready when its T3 link answers with full access before it expires, its machine runs, and its SSH probe passes.
The probe also needs 1 GB of free RAM and 2 GB of free disk.
A Boat worker also needs included hours left, no start charge and paid extra starts off.
Each row that is not ready names every reason, for example a stopped sandbox or an unreachable link.

Run `t3-workers route` before heavy work. It prints `local`, `remote` with the chosen worker, or `queue`.
This PC counts as busy in game mode (`$XDG_RUNTIME_DIR/modo-jogo`), under high load or with low free RAM.
Work stays local while this PC is free. Busy work goes to the ready worker with the fewest leases per slot.
Ties follow the config order. With no ready worker, keep light work local and queue the heavy step.

With `"prefer": "remote"` in the config, work goes to a worker even while this PC is free.
`route` then prints `start` when every running worker is full or unusable and a stopped one may start. Run `t3-workers acquire` on it first.
When no worker can run, a free PC still takes the work. The queue follows the same order.
`boat-dev run` uses the routed worker unless `BOAT_DEV_WORKER` or `BOAT_DEV_SSH_HOST` names one.
With no usable worker it stops with exit 75, so run the command here or queue it.

## Queue

`t3-workers queue add --dir DIR -- CMD` copies the job's files into a snapshot and records the Git revision.
The snapshot holds tracked files and untracked files that Git does not ignore.
Credential names never enter it, in any letter case. Examples are `.env`, `.npmrc`, `.netrc`, `auth.json`,
`*.key`, `*.pem`, `*.keystore`, `*secret*`, `*token*` and `*credential*`.
Tracked source files and non-hidden source or route directories matched only by `*token*` (such as `board/token.py`,
`tokens.css`, `auth/token.go`, or `[token]` route segments containing source code) stay included, while credential
files, dotfiles, data/config files and untracked `*token*` files remain excluded.
When tracked files are omitted by secret exclusions, `t3-workers` prints a stderr warning with only their relative paths
(never file contents).
Login directories such as `.docker`, `.kube`, `.aws` and `.ssh` stay out whole. The full list is `SECRET_NAMES` in the tool.
The job always runs that snapshot, so later edits to the checkout never change a queued job.
Adding the same command on the same content again returns the existing job.

`t3-workers queue run` runs queued jobs on the routed worker, or locally in a throwaway copy when this PC is free.
It always checks SSH and capacity before it sends work. This PC runs one job at a time unless `local.slots` says more.
It exits 75 while jobs still wait. The `t3-workers-queue.timer` user timer runs it every five minutes.
The timer does nothing until `~/.config/t3-workers.json` exists.
Only one runner works at a time. A changed or missing snapshot marks the job `stale`.

Each created job gets its own run id. On a worker, each run id and generation runs once, in its own directory, under a lock.
The job writes its output to a file and records its exit code, so it finishes intact if the link drops.
A job whose link dropped stays tied to the same worker until that worker reports its result.
If that worker's T3 environment, SSH host or sandbox changes first, the job becomes `interrupted`.
A later attempt waits while the job runs and then replays the stored result.
A start marker without a result means the worker stopped mid-run. That job becomes `interrupted` and never reruns blind.
After three failed links the job becomes `interrupted`. A lost local or fresh-sandbox run also stops there.
`t3-workers queue retry KEY` starts a new generation on purpose. `queue remove KEY` deletes a job and its snapshot.

## Plan pace, parallel work and Boat starts

The pace spreads the included machine time left over the days until the plan ends.
`status` shows it as credit hours per day next to the hours used in the last 24 hours.
A reserve of 10% stays untouched. A large machine counts twice per hour.
An ended period, missing plan data or any chance of a charge leaves nothing to start with.
Every start reserves its whole lifetime in `~/.local/state/t3-workers/reservations.json`.
Later runs subtract what is still reserved, so a resumed sandbox counts before Boat reports its use.
A reservation stays until that lifetime ends, even after a fresh sandbox finishes, in case its delete failed.
Missing usage data, an unknown sandbox lifetime or a lifetime that runs past the plan end blocks the start.
A resume also needs a T3 link with full access that has not expired, and a configured SSH host.
A sandbox that already runs costs the same busy or idle, so the pace never blocks work on it.

With `"autoStart": true`, `queue run` resumes a stopped Boat worker when jobs wait and the pace has room.
A plain resume keeps the sandbox lifetime, so it stops by itself.
Each wave reloads the config, so `"allowStarts": false` applies to the next start.
`queue run --parallel N` runs up to N jobs at once. A worker takes at most its `slots`, capped at half its CPUs.

A job added with `--ephemeral` may also run on a fresh Boat sandbox from the `dev-base` snapshot.
Such a sandbox leaves through Boat's own IP, not through the tailnet exit node. Use it only for jobs with no secrets.
The `ephemeral` block caps how many sandboxes may run at once. Each one reserves its full timeout from the pace.

Boat gives a resumed sandbox new SSH host keys. With `"pinHostKey": true`, the queue checks the key before it uses SSH.
It reads the key through the Boat API and through the tailnet. Only a match updates the pinned key.
Pinned keys live in `~/.local/state/t3-workers/known_hosts`. The tool never edits `~/.ssh/known_hosts`.
A mismatch keeps SSH blocked. `t3-workers pin-host-key NAME` runs the same check by hand.

## Video renders on Boat

`boat-render` starts a sandbox only when the pace holds its whole lifetime plus one CI start.
It fails closed when `t3-workers status --json` cannot say so. Then `auto` mode renders locally, except during a game,
and `--mode boat` exits 75. During a game, `auto` also exits 75 when Boat is signed out.
The default is one `default` machine for one hour. `--type large` costs twice as much. `--ttl SECS` allows a longer render.
Each sandbox has a row in `~/.local/state/boat-render/sandboxes.json` until its delete is confirmed.
The next run deletes recorded sandboxes that outlived their time. It never touches one that is not in that file.

## What agents do on their own

An agent may acquire a coordinated lease with `t3-workers acquire NAME --purpose PURPOSE --work-id ID --json` (or `t3-workers start NAME`) when heavy work needs a stopped Boat worker. The same plan, pace and authorization checks apply.
After a resume, the controller never treats Boat `running` alone as ready: it waits with bounded exponential backoff until T3 answers and confirms the configured `environmentId` and `expectedUrl` (failing closed even if `urls` is missing, and pinning the host key when `pinHostKey` is enabled).
If readiness, identity, pace, or manual-stop rules refuse a wake, the command exits non-zero with `outcome: "blocked"` (never `success`) and stores a private (`0600`) local record readable while the VM is offline.
Concurrent consumers share one start lock so only one resume runs, duplicate `workId` requests are blocked instead of duplicating work, leases without `--pid` rely on TTL/heartbeat instead of a transient shell parent, and dead or expired leases are reaped as `interrupted` without rerunning blind.
Consumers extend long work with `t3-workers heartbeat NAME --lease ID` and finish with `t3-workers release NAME --lease ID --status success|blocked|failed|interrupted --evidence FILE --collected` (unknown, reaped or expired leases are reaped under the lifecycle lock before validation and rejected instead of resurrected; releasing without `--evidence` requires explicit `--collected` plus a non-empty `--summary`), persisting private (`0600`) minimal results and evidence under `~/.local/state/t3-workers/results/` (`t3-workers results` reads them offline).
Uncollected failures stay recorded in `collection.failedRuns` (in `~/.local/state/t3-workers/lifecycle/<worker>.json`) and remain sticky through later jobs so `guard` keeps auto-pause blocked until you inspect `t3-workers results`, recover any needed artifacts from the VM, and pause the VM manually with `boat stop` if desired (there is no automatic or broad reset).

`t3-workers guard` runs every two minutes from its own `t3-workers-guard.timer`, so a long queue run never delays it. It coordinates its initial VM state read, lifecycle updates and final pause under the worker start lock, reading each running Boat worker's stop time, local leases, fresh queue jobs and T3 threads (re-pinning a verified host key if needed).
The `projects` list on the worker names the project folders whose threads it reads.
Active leases, threads, or jobs keep the worker alive with finite TTL extensions (`boat extend --ttl`, never `--no-auto-stop`) when less than `guard.extendBelowSeconds` remains, inside both the plan pace and the configurable session ceiling (`guard.maxSessionSeconds`), skipping any extension that would shorten remaining time.
Before reaching `maxSessionSeconds` (within `guard.warnBeforeCeilingSeconds`), `guard` warns in `~/.local/state/t3-workers/guard.log` and by desktop notification, and refuses further extensions once the ceiling is reached.
When `guard.autoStop` is true, `guard` coordinates its final pause under the worker start lock with `start`, `acquire` and queue claims, re-reads jobs, leases, threads, VM state and hydration, persists stop intent before calling `boat stop` (never `--force` or `delete`), and pauses only a VM that the controller itself started after `guard.graceSeconds` of confirmed global idleness and verified local collection.
When Boat reports hydration only after the start, `guard` records it later if the VM still has the stop time the controller expects; a moved stop time counts as a manual session, even after a later extension.
Only a confirmed zero-exit `boat stop` authorizes later automatic resume; if `boat stop` fails while the VM is still running, pending stop intent is cleared so a subsequent manual stop is still respected, while any failed, uncertain, or interrupted stop blocks automatic wake across `status`, `start`, `acquire`, and `queue` (even with matching hydration or near expiry) until cleared explicitly with `--clear-manual-stop`.
Manual sessions (already running or rehydrated outside the controller), manual stops (reported as a `status` `startBlocker` immediately even before `guard` runs — cleared only explicitly with `--clear-manual-stop`), unverified collection failures, and uncertain states (unreadable Boat info, hydration or threads) are respected and never auto-paused or fought.
`boat-dev` validates sync directories before acquiring leases or touching the network (preserving `--dir none`), uses `t3-workers allowed-files` for both SSH and ephemeral runs (including validated queued non-Git snapshots and forwarding tracked-file omission warnings), keeps isolated per-run remote workspaces intact for output recovery (reporting `<host>:~/<path>` even on failed transfers, with no automatic `rm -rf` cleanup), avoids leaking raw command text in summaries, marks SSH 255, `rsync`, `tee` and signal interruptions as `interrupted` with failed collection, and preserves the private local temp evidence file (failing if the command otherwise succeeded, without printing raw `release` output or `outputTail` in warnings) whenever controller release fails, returns malformed JSON, or reports `collected: false`.
A stopped sandbox keeps its disk for 14 days. `t3-workers start NAME` brings it back to recover work or data.

## Bringing work back

The PC always connects to a worker. A worker never gets a link or a route back to the PC.
That keeps a fooled agent on a worker from reaching the agents on this PC.
Threads that run on a worker still show in T3 on the PC and the phone, where you read and answer them.

Code comes back in one of two ways. With a scoped GitHub token on the worker, agents push a branch or open a PR.
Without one, run `t3-workers fetch NAME REMOTE_DIR --into DIR` from the PC.
It commits the worker folder's current state, uncommitted and untracked files included, through a throwaway index.
The worker's own index, branch and files stay unchanged. The PC then fetches that commit into the branch `boat/NAME/FOLDER`.
Do this before a stop that `guard` warns about.
A native two-way thread move needs a link in both directions. Keep that for a trusted machine such as the mini PC.

For a T3 delegate, take `environmentId` from `t3-workers route`.
Before `delegate_task`, confirm the project and revision there with `t3_project_list` and `git rev-parse`.
A separate delegate is new work on the worker. `t3_thread_handoff` moves a whole thread and is a different act.

## Config

`~/.config/t3-workers.json` lists workers in order of preference. It stays on this machine.

    {"allowStarts": true, "reserve": 0.1, "prefer": "remote",
     "workers": [
      {"name": "minipc", "environmentId": "<T3 environment id>", "sshHost": "minipc",
       "provider": {"kind": "always-on"}},
      {"name": "boat", "environmentId": "<T3 environment id>", "sshHost": "boat-worker", "slots": 4,
       "provider": {"kind": "boat", "sandbox": "<sandbox id>", "minIncludedHours": 20,
                    "autoStart": true, "pinHostKey": true},
       "projects": ["/home/user/Projects/app"]}],
     "guard": {"extendBelowSeconds": 900},
     "ephemeral": {"maxSandboxes": 4, "type": "large", "multiplier": 2, "timeoutSeconds": 3600},
     "local": {"maxLoadPerCpu": 0.75, "minMemGb": 6, "slots": 1}}

`always-on` fits any machine with no billing, such as a mini PC or another cloud host.
The `boat` kind adds the sandbox state and plan checks.

## Adding the mini PC

1. Install T3 Code on the mini PC and run `t3 up`. Join it to the tailnet with its own ACL tag.
2. On this PC, link it with `t3 environment link`. Check it with `t3 environment list`.
3. Add an SSH host alias `minipc` with its own key. Check the host key on the first connection.
4. Register each project there through T3, then check the project and revision from this PC.
5. Put the `minipc` worker first in `~/.config/t3-workers.json`.
6. Run `t3-workers status --probe`. The row must say `ready`.
7. Run `python3 scripts/test-t3-workers.py`. The tests cover a mini PC replacing Boat by config alone.
8. Send one small delegate and one queued job there and check the result on the requested revision.

Retire Boat by removing its row and the `ephemeral` block, then stop the sandbox from the Boat CLI yourself.

## Rollback

Remove `"prefer"` to keep work on this PC while it is free.
Set `"allowStarts": false` to stop every Boat resume and every fresh sandbox at once.
Set `"guard": {"autoStop": false}` to disable automatic pausing of idle controller-started VMs.
Set `BOAT_DEV_CONTROLLER=0` in the shell or `~/.config/boat-dev.env` to bypass controller lease management in `boat-dev`.
Run `systemctl --user disable --now t3-workers-queue.timer t3-workers-guard.timer` to stop the automatic runs.
Delete `~/.config/t3-workers.json` to route nothing. Running jobs finish.
Queued jobs, local results and snapshots stay in `~/.local/state/t3-workers` until removed.
Remove the tool with `chezmoi forget ~/.local/bin/t3-workers` and delete the file.
