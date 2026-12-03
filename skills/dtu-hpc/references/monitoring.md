# Monitoring jobs

Two layers, deliberately small and removable:

1. **`hpc watch`** polls the local ledger and LSF, writes events, and optionally
   sends macOS notifications.
2. **`hpc events`** is the agent-facing feed. The agent reads unread events and
   pulls logs or proposes the next action.

No job-side wrapper is required for the MVP. LSF supplies terminal states; the
watcher adds the event history, stall detection, and a place for the agent to
look without guessing.

## Start

```sh
hpc login                     # watcher cannot prompt for the DTU password
tmux new -d -s hpc-watch -c "$PWD" 'hpc watch --notify'
hpc events --unread           # agent or human reads what happened
```

`hpc watch` runs in the foreground at a 60 s interval. Use `--once` for a cron
job or a manual check. Stop the tmux session with
`tmux kill-session -t hpc-watch`.

Without tmux, run it in the foreground and stop with Ctrl-C, or background it:

```sh
nohup hpc watch --notify >> .git/hpc/watch.log 2>&1 &
echo $! > .git/hpc/watch.pid
kill "$(cat .git/hpc/watch.pid)"
```

Useful variants:

```sh
hpc watch --once --stall-minutes 45
hpc events --unread --json
hpc events --all             # history, does not change the unread offset
hpc events --peek            # show unread without marking them read
```

## What it watches

- Jobs in `.git/hpc/jobs.jsonl` for the current repo. The ledger is re-read on
  every poll, so a job submitted after the watcher starts is picked up without a
  restart.
- `bjobs -w -a` statuses, including array element ids (`123[1]`).
- The newest `logs/<job_id>*` mtime for RUN jobs, used for stall detection.

Events are appended to `.git/hpc/events.jsonl`; watcher state is in
`.git/hpc/watch-state.json`. Both stay inside `.git/` and are never committed.

## One watcher per repo

`hpc watch` takes an exclusive `flock` on `.git/hpc/watch.lock` for its whole
run. A second watcher fails immediately with `another watcher is running`; this
prevents duplicate events and offset races. Stop the first one, or use
`hpc events` (which never writes to the ledger/state) while it runs.

Event appends use one `O_APPEND` write, and the state file and unread offset are
written atomically (temp file + rename), so a crash mid-write leaves the previous
good file rather than a truncated one.

Event kinds: `state`, `completed`, `failed`, `stalled`, `resumed`, `unknown`,
`monitor_error`, `monitor_recovered`.

Failure states are `EXIT`, `KILL`, `TERM`, and `ZOMBI`; a mixed array reports
the failure and counts failed elements. `UNKWN` emits one `unknown` event but is
retried, so a later terminal status is still reported.

## Agent loop

At the start of a session and before deciding a job is still healthy:

```sh
hpc events --unread
```

For a `failed` or `stalled` event, inspect the log and run directory:

```sh
hpc logs <id> --index <n>    # arrays
hpc pull <id>                 # metrics/logs, excludes code/
```

The watcher never resubmits, kills, or merges. Those remain explicit decisions.

## Limits

- It only knows jobs submitted by `hpc` **in this repo**; other projects have
  their own ledgers.
- If SSH auth expires, the watcher records one `monitor_error` and then stays
  quiet until auth returns, when it records `monitor_recovered`. It cannot
  prompt for the DTU password in the background.
- Stall detection uses log mtime. Buffered output can look like a stall; raise
  `--stall-minutes` or set it to `0`.
- LSF may purge finished jobs from `bjobs -a`; run the watcher while jobs are
  pending/running, or rely on the ledger state already recorded.
- macOS notifications are best-effort; stdout in the tmux session is the
  durable log.

## Removal path

The feature touches no submission code. To scrap it, remove the `watch` and
`events` subparsers plus their helpers/tests and this reference, then delete
`.git/hpc/events.jsonl`, `.git/hpc/events.offset`,
`.git/hpc/watch-state.json`, and `.git/hpc/watch.lock`.
