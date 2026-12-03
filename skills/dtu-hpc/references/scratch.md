# Scratch space: seeing and cleaning pollution

Two commands, split by risk:

- **`hpc scratch`** is read-only. It shows quota, filesystem headroom, top
  consumers, per-repo kit usage, and large files.
- **`hpc clean`** prunes the kit's own old snapshots. It is **dry-run by
  default** and never touches datasets, checkpoints, HF cache, or venvs.

## Quotas are per user and per pool

Cluster free space is not your allotment. `/work3` reports a 953 TB BeeGFS
filesystem, but your quota can be 300 GiB on one storage pool. `/dtu/p1` is a
60 TB project filesystem with a separate per-user quota.

BeeGFS pools are **separate filesystems**. `du -x /work3/$USER` silently skips
data on other pools (for example `hf/` and `hpc/` can live on different pools),
so the overview does **not** use `-x`.

Check the raw tools on the login node if needed:

```sh
getquota_work3.sh     # per-pool table; read used vs hard, and the file count
getquota_p1.sh        # one line: "You are using X of Y quota"
```

## Overview: `hpc scratch`

```sh
hpc scratch                       # /work3/$USER and /dtu/p1/$USER
hpc scratch --json                # agent-friendly
hpc scratch --top 12 --large-gb 5
hpc scratch --root '/work3/$USER' --timeout 300
```

For each root it prints:

- **cluster fs**: total/used/avail from `df` (the filesystem, not your quota);
- **quota**: used/hard and a pressure level (`ok`, `WARN` >= 75%, `CRITICAL` >= 90%);
- **measured**: the `du` total for the root;
- **top consumers**: immediate children by size;
- **kit projects**: `hpc/<repo>` totals with a `jobs/`, `venvs/`, `hf/` breakdown (where old snapshots accumulate);
- **large files**: files above `--large-gb`, with date and a class:
  `hf-cache`, `code-snapshot`, `home`, or `review`.

`review` is the pollution signal: a large file outside the known caches. Only
you can decide whether it is a checkpoint worth keeping, a duplicate download,
or an abandoned run.

Scans are bounded by `--timeout` (default 180 s per scan). A huge directory can
time out; the output then says **partial** instead of pretending the size is
known. Raise `--timeout` for a complete walk.

### Reading it

- `CRITICAL` quota: free space before the next big run.
- A large `hpc/` breakdown: old job code snapshots; run `hpc clean`.
- A large `hf/`: expected for model work; prune with `hf cache` if needed.
- `review` files in `/dtu/p1`: likely checkpoints or datasets; keep or move to
  an HF repo, do not leave them in scratch indefinitely.
- `/work3` and `/dtu/p1` are **not backed up**.

## Cleanup: `hpc clean`

Scope is the **current repo's** `remote_root` (`/work3/$USER/hpc/<repo>`), and
only its `jobs/`, `interactive/`, and `env/` directories.

```sh
hpc clean                                  # dry-run: show candidates
hpc clean --older-than 30 --keep 3         # tune the plan
hpc clean --apply                          # delete the plan
hpc clean --whole --apply                  # delete old job dirs entirely
```

Defaults and behaviour:

| Option | Default | Meaning |
|---|---|---|
| `--keep` | 5 | keep the newest N per scope (`jobs`, `interactive`, `env` separately) |
| `--older-than` | 14 days | never touch anything newer |
| `jobs/` | `code/` only | preserves logs and results; `--whole` deletes the run dir |
| `interactive/`, `env/` | whole dir | they are only shipped code snapshots |
| `--apply` | off | deletion requires it; without it, nothing changes |

Guards:

- entries must be **direct children** of `jobs/`, `interactive/`, or `env/`;
- symlinks are not matched by the remote `find -type d`;
- paths with whitespace or `..` are refused;
- paths outside `remote_root` are refused;
- run ids still in the ledger are skipped;
- the remote root itself (`/`, `/work3`, `/home`, ...) cannot be cleaned.

The venv is never deleted. `env/` snapshots are removed, not the venv built from
them; the next `hpc sync-env` reuses it.

## What it does not delete

`hpc clean` deliberately does **not** prune:

- `HF_HOME` (`/work3/$USER/hf`) — use `hf cache scan` / `hf cache delete`;
- venvs (`/work3/$USER/hpc/venvs/*`) — remove a stale one manually when no job
  uses it;
- project data under `/dtu/p1/$USER` or arbitrary `/work3` directories.

For those, `hpc scratch --json` gives the paths and sizes, then a deliberate
manual decision. Example review command:

```sh
find /dtu/p1/$USER/<project> -type f -size +1G -printf '%s\t%TY-%Tm-%Td\t%p\n' |
  sort -nr | head -20
```

Never bulk-delete a dataset or checkpoint directory you did not create; check
the project README and `data.lock.json` first.

## Hygiene: leave no scratch behind

`AGENTS.md` §2 makes this a standing rule. On DTU it means:

- Delete one-off venvs, scratch copies, and temp dirs you created for a smoke or
  an interactive check. A test venv in `/work3/$USER/hpc/venvs/` is not a
  project venv.
- `hf cache delete <repo>` for models or datasets downloaded only for a one-off;
  never bulk-delete a cache others may share.
- `hpc clean` for the repo's old run snapshots (dry-run first).
- Run `hpc scratch` after the work and report what you removed and what remains.

## Agent loop

1. Before a large run, `hpc scratch --json`; refuse to start if the target quota
   is `CRITICAL`.
2. After a run, `hpc clean` (dry-run) and review the plan.
3. `hpc clean --apply` only for old snapshots; never for unreviewed `review`
   files.
4. Report reclaimed space and remaining `review` items in the issue/PR thread.

## Observed 2026-12-03

- `/work3/roraa`: quota **299.9 / 300 GiB (100%, pool 6)**; `hf/` 90.6 GiB;
  `hpc/inkling-2-mini-compression` 84.9 GiB, of which `jobs/` is 84.6 GiB.
- `hpc clean --remote-root /work3/roraa/hpc/inkling-2-mini-compression
  --whole --older-than 0 --keep 3` (dry-run) found **43 old runs, 40.9 GiB
  reclaimable**; the newest 3 runs held the rest.
- `/dtu/p1/roraa`: **86 / 500 GB (17%)**, almost all in `patientsim-scratch/`
  (about 42 GiB of it large HF blobs under a project-local `hf/` cache).
- Cluster filesystems were 52% (`/work3`) and 59% (`/dtu/p1`) full, which is not
  the user's quota.

This is exactly the pattern to look for: a project's `jobs/` holds model
checkpoints, and the quota is consumed by a handful of recent runs.
