---
name: dtu-hpc
description: Use when the user wants to run code on DTU's LSF HPC cluster (login*.hpc.dtu.dk), submit or inspect bsub jobs, open an interactive GPU node, or move code/data/results between a local Mac and /work3. Covers one-auth-per-session SSH multiplexing, SHA-pinned code snapshots, GPU queues, and result pull.
---

# DTU HPC

Local-first workflow: edit and test on the Mac, ship an immutable `git archive` snapshot at a SHA, run under LSF, pull results back. The HPC side never needs GitHub credentials.

**Hard constraint:** outside DTU, auth requires SSH key **+ key passphrase + DTU password**. Unattended passwordless access is impossible without an always-on DTU relay. The goal is *one authentication per working session*, with jobs surviving disconnects.

## First run

```text
hpc init                 # detect the DTU SSH alias; write config
hpc login                # one Terminal auth for this session
hpc sync-env             # build/sync the shared venv when env inputs change (no-op otherwise)
hpc doctor               # local + remote checks
hpc stage                # ship HEAD for the interactive check (then hpc exec / hpc gpu)
```

## Preconditions

- `hpc init` has written `~/.config/dtu-hpc/config.ini`; pass `--ssh-host <alias>` if `~/.ssh/config` is not detected.
- `hpc doctor` is all `ok` (local git/ssh/rsync, live master socket, remote `bsub`/`bstat`/`rsync`/`uv`, venv matching the current environment inputs (`uv.lock`, `pyproject.toml`, `.python-version`, `uv.toml`); missing global/project secrets files are notes, a wrong mode fails).
- If the socket is dead or stale, `hpc login` opens a visible Terminal; the human types the DTU password. Never store it, never use `sshpass`. `hpc doctor` never prompts.
- Batch work runs under LSF and is unaffected by SSH drops. Interactive work belongs in `tmux`.

## Workflow

1. **Local smoke first.** Unit tests + a tiny CPU run. Do not spend a GPU slot on "does it import".
1b. **Pick the resource honestly.** GPU only for local model inference. A job
    that only calls an external API (judge/student) and does CPU work belongs on
    the `hpc` CPU queue, not `p1`/`gpua100`.
2. **Commit.** The CLI ships `HEAD`; a dirty tree is refused. WIP commits on a feature branch are fine.
2b. **Interactive check — required before the first batch run of any code path.**
    `hpc stage` → `hpc gpu p1` (or `hpc shell` for CPU-only work); `cd
    .../interactive/current` and run the *real* entry point on a tiny slice. Local
    tests answer "does it import"; only the cluster answers "does it authenticate,
    decode audio, download weights, interleave datasets, write to `/work3`". Those
    failures take seconds on a shared node and a queue cycle in batch — one project
    lost a night to three of them in a row. Shared nodes: short tests only.
    **Agents cannot drive tmux:** use `hpc exec -- <command...>` instead. It runs
    one command against the staged snapshot on `hpcint`, streams output, and exits
    with the command's status (`--timeout` kills it; `-n`, `-R` set resources).
    **Do not use `hpc exec -q` with shared interactive GPU partitions** (`gpua100i`,
    `p1i`, ...): DTU requires `gpua100i` to be accessed only through `a100sh`, and
    direct agent submissions violate site policy. Keep `hpc exec` for short CPU
    `hpcint` checks; run GPU jobs (including short smokes) through batch
    `hpc submit` on `p1`, or ask the human to run a true interactive check on
    `a100sh` / `hpc gpu p1`. This is enforced programmatically: `hpc exec` and
    `hpc submit` (including dry-run and `--queue` overrides) refuse `gpua100i`,
    `p1i`, and other interactive GPU partitions.
    Defaults: `rusage[mem=2GB]` per slot and `span[hosts=1]` (silences LSF's advisory lines); `uv` is on PATH, so `uv run --script file.py` with inline (PEP 723) deps works. It never runs `bsub -Is` through the SSH master. Never do that by hand: it
    wedged the master and cost a re-authentication.
    **Fallback when `hpc exec` is unsuitable** (e.g. the check needs a GPU or more
    than an interactive node offers): submit a tiny batch smoke instead (one unit of work, e.g. one persona and two turns,
    on the *same queue and resources* as the real job, `-W 0:15`). It satisfies
    this rule when it runs the real entry point end to end; a bare import check
    does not.
3. **Dry run.** `hpc submit jobs/<job>.lsf --dry-run` to inspect the rendered script and paths. Dry-run ships nothing and therefore allows a dirty tree; it still renders `HEAD`.
4. **Submit.** `hpc submit jobs/<job>.lsf` → job id, run dir, ledger entry in `.git/hpc/jobs.jsonl`.
5. **Watch.** `hpc logs <id> -f` (follow) or `hpc status <id>` (compact table; add `--detail` for `bstat` output, pending reasons from `bjobs -p`, and array history). `bpeek` shows output of running jobs. For hands-off monitoring, run `hpc watch --notify` in the foreground or background (see `references/monitoring.md`), and read `hpc events --unread` before assuming a job is still healthy.
6. **Pull.** `hpc pull <id>` → `runs/<run_id>/`. Commit small metrics; upload large artefacts to a private HF repo.

## Commands

```text
hpc init [--ssh-host A]    # write config; detect a DTU alias in ~/.ssh/config
hpc login                  # ensure master socket (opens Terminal if re-auth needed)
hpc sync-env [--force] [--project-root P]  # sync the shared venv; no-op when the env manifest matches
hpc secret set NAME        # set a user-wide secret via stdin/prompt; mode 600
hpc secret set --project NAME  # set a repo-scoped secret
hpc secret list [--project|--all]  # names only; default is global
hpc doctor                 # local + remote prerequisites; never prompts
hpc stage                  # ship HEAD to /work3/.../interactive/current
hpc shell                  # linuxsh shared CPU node, in tmux
hpc gpu a100|v100|sxm2     # shared GPU node, in tmux (short tests only)
hpc gpu p1                 # p1gpush (2 shared H100s — 80 GB, 81 GB physical)
hpc exec [-n N] [-R R] [--timeout T] -- CMD...  # one command on the CPU hpcint queue, streamed (agent-friendly; do NOT target interactive GPU partitions)
hpc submit jobs/job.lsf    # [--dry-run] [--name NAME] [--project-root P] [--allow-dirty] [--allow-uncapped]
hpc status [id] [--hosts] [--detail]  # compact table; --hosts adds exec/from; --detail uses bstat
hpc cancel <id>            # bkill (login shell) + mark cancelled in the ledger
hpc logs <id> [-f] [--index N]  # tail per-element logs for arrays
hpc pull <id> [--dest D] [--include-code]  # rsync; code/ is skipped by default
hpc scratch [--json] [--root P]... [--top N] [--large-gb G] [--timeout S]  # quota, top consumers, large files
hpc clean [--keep N] [--older-than D] [--whole] [--apply] [--json]  # prune old snapshots; dry-run by default
hpc watch [--once] [--notify]  # poll ledger jobs and write events (60 s loop)
hpc events [--unread] [--json] # agent-facing event feed
```

## Job scripts and queues

- **Stay on one queue.** Default GPU batch queue is `p1`. Do not rotate queues because a snapshot shows fewer “jobs ahead”: `bstat`/`classstat`/`showstart` estimates are noisy, and killing a pending job loses its position. Switch only for (a) explicit user instruction or (b) a hard resource mismatch (GPU model/memory, walltime, access/quota) that `p1` cannot satisfy. State the reason once in the issue/PR and make one deliberate switch — never a shuffle loop.
- **Interactive `*i` queues reject walltime** (`bsub error: walltime not supported!`). `hpc exec` omits `-W` for `hpcint*` and `*i` queues (`p1i`, `gpua100i`, ...); its `--timeout` still bounds the local poll/kill. Batch queues keep `-W`.
- **Never target shared interactive GPU partitions from agent-driven jobs** (`hpc exec -q gpua100i`, `hpc exec -q p1i`, raw `bsub` to `*i` queues). DTU admin policy is that `gpua100i` is only meant to be used through `a100sh`; `p1i` is likewise a human debug partition (`p1gpush` via `hpc gpu p1`), not an agent batch queue. Use `hpc submit` on batch `p1` (or another batch GPU queue only for a hard hardware mismatch), including tiny `-W 0:15` GPU smokes. If a true interactive GPU check is required, ask the human to run it on `a100sh` / `hpc gpu p1`. The CLI enforces this: `hpc exec` and `hpc submit` refuse interactive GPU queues.
- Start from `templates/job.lsf` / `templates/smoke.lsf`. These live at the **kit root** (`<kit>/templates/`, where `<kit>` is the parent of `bin/`: `dirname "$(dirname "$(readlink -f "$(command -v hpc)")")"`), not inside this skill directory; `research-init` also copies them into each project's `templates/`. Placeholders `{{CODE_DIR}}`, `{{RUN_DIR}}`, `{{SHA}}`, `{{JOB_NAME}}`, `{{VENV}}`, `{{HF_HOME}}`, `{{UV_CACHE}}`, `{{SECRETS}}`, `{{PROJECT_SECRETS}}` are rendered by the CLI.
- **`rusage[mem]` is charged per slot**, not per job: `-n 8` with
  `rusage[mem=48GB]` reserves **384 GB** of host memory and will queue for hours
  behind jobs that fit. Divide the total you want by the slot count. `hpc submit`
  now prints the product before submitting; read that line.
- **`-M` must stay within 5% of the per-slot `rusage[mem]`** or the site esub
  aborts with "The memory limit must not exceed the usage by more than 5%".
  Setting `-M` equal to the rusage is always safe; the old "1 GB" rule fails
  below 20 GB per slot (16 GB + 1 GB is 6.25%).
- **Copy the bulk of the script, not just the BSUB block**, from the template: it
  sets `TMPDIR` inside the run dir (never the shared `/tmp`) and sources secrets
  under `set -a`, without which a bare `NAME=value` secrets file stays invisible to
  python even though `${NAME}` looks set.
- GPU queues: `gpua100`, `gpul40s`, `gpuv100`, `gpua10`, `gpua40`, plus `p1` (Hopper H100 — 80 GB, 81 GB physical; project shares, max 1 node/job); request with `#BSUB -gpu "num=1:mode=exclusive_process"`.
- CPU queue `hpc` (72 h max). Default walltime is only 15 min — always set `-W`.
- Interactive dev nodes: `a100sh`, `voltash`, `sxm2sh`. Shared; use them for a one-step check, then submit batch.
- Check availability with `classstat <queue>`, `nodestat -g <queue>`, `showstart <id>`.
- **Default to one job with an internal loop.** Chunk into roughly 2–8 jobs when the total exceeds one walltime, and use an array only for many substantial independent units where parallel throughput is the point. Arrays are N queue entries with no co-scheduling guarantee; cap them (`-J "name[1-N]%K"`), and never array work that needs one node or multiple GPUs together. The CLI refuses an uncapped array; add `%K` or pass `--allow-uncapped` for an intentional exception. See `references/queues.md#one-job-vs-chunked-vs-array`.
- Checkpoint every unit. Array tasks must write per-task files (`out/$LSB_JOBINDEX.jsonl` or `$LSB_JOBID/$LSB_JOBINDEX/`), never append to one shared file concurrently.

## Guardrails

- Never run training or applications on the login node; only submit and inspect.
- Never submit agent-driven jobs directly to shared interactive GPU partitions (`gpua100i`, `p1i`, ...); `gpua100i` is `a100sh`-only per DTU admin policy. Use batch `hpc submit` (CLI-enforced).
- `hpc sync-env` is the bounded exception: one `uv sync --locked` per environment-input change, using the UV cache, with a 10-minute timeout. It is for Python packages only — HF weights/datasets still belong on compute nodes. If a login-node HF download hangs, stop and submit a short cache job; set `HF_HUB_OFFLINE=1` only after that job has populated `HF_HOME`. Bound any login-node cache test with `timeout 60`.
- Queues are shared: keep at most one smoke/pilot job in flight; check `hpc status` and the ledger before submitting, and `hpc cancel <id>` duplicates. Never kill a pending/running job solely to chase a shorter queue.
- Never put tokens, keys, or the DTU password in the repo or job scripts. Local `export` does not cross `hpc submit`; use `hpc secret set NAME` (or `--project`), then source `{{SECRETS}}` and `{{PROJECT_SECRETS}}` in the job (see `references/sync.md`). Project scoping is organizational, not an access boundary.
- Code is immutable per run: if you need a change, commit and submit a new job; do not edit `{{CODE_DIR}}`.
- Data lives in `/work3/$USER` (not backed up) or a private HF repo pinned by revision; home is 30 GB and backed up. Run `hpc scratch` before a large run and after it; the quota is per user and per pool, and the cluster free space is not your allotment.
- `hpc clean` is dry-run by default and only prunes the current repo's old `jobs/`, `interactive/`, and `env/` dirs. It never deletes datasets, checkpoints, HF cache, or venvs; see `references/scratch.md`.
- **Clean up after yourself.** A smoke or interactive check often creates a one-off `uv venv`, scratch copy, or HF download; remove it before reporting. A test venv under `/work3/$USER/hpc/venvs/` is not a project venv. Run `hpc scratch`, then `hpc clean` (dry-run first), and state what you removed or left.
- Large artefacts go to a private HF repo **or bucket** (`hf sync` / `hf buckets cp`); `hf upload --repo-type dataset` does not work on a bucket.
- Pull metrics and logs with `hpc pull`; do not rsync gigabytes of checkpoints back.
- The watcher is advisory: it never resubmits, kills, or merges. Check its events before acting on a job that may have failed.
- If auth needs a human, stop and say so; do not attempt to automate the DTU password.

## References

- `references/auth.md` — SSH key, ControlMaster, re-auth, tmux, security.
- `references/sync.md` — code snapshots, HF data pinning, buckets, run manifests, result flow.
- `references/queues.md` — queue parameters, template guidance, API-bound CPU jobs, smoke/batch tiers.
- `references/monitoring.md` — `hpc watch`/`hpc events`, event schema, limits, removal path.
- `references/vllm.md` — serving a model with vLLM on p1: happy path, pins, resource request, and the traps (ZMQ socket path, esub `-M` rule, env lock location).
- `references/scratch.md` — quotas vs cluster free space, `hpc scratch` overview, and `hpc clean`'s dry-run-first cleanup and safety guards.
- `references/troubleshooting.md` — IPv6/DNS and login-node HF hangs, bucket-vs-repo errors, import races, walltime kills.
