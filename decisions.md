# Decisions

Append-only log. Entries follow the `AGENTS.md` §1.8 format (date-title heading, then Context / Decision / Alternatives / Refs / Tags). Never rewrite history — record reversals as new entries. Decisions made before this log exists (issues/PRs #1–#14) live in the merged PR history.

Older entries (2026-10-16 through 2026-10-20) moved verbatim to [`decisions-archive.md`](decisions-archive.md) on 2026-10-22 (#54) to keep this file under the ~100-line threshold. Compact index:

- 2026-10-16 — Long runs report plain progress lines, not bars — progress, ux, agents.
- 2026-10-16 — Contract version marker, starting at v1.0 — template, versioning.
- 2026-10-16 — No home-grown trackio skill — use trackio's official one — tracking, skills, maintenance.
- 2026-10-16 — Bootstrap revamp: no `experiment` label, pytest seeded, README skeleton — bootstrap, workflow, template.
- 2026-10-16 — Contract cleanup: de-duplicated rules, §1.4 bulleted, logs split into §1.8 — template, cleanup, versioning.
- 2026-10-19 — DTU HPC: local-first control plane, one auth per session — hpc, workflow, auth, sync.
- 2026-10-20 — HPC storage: BeeGFS default, project NFS override — hpc, storage, workflow.
- 2026-10-20 — HPC first-run: detect the SSH alias, store secrets remotely, sync one venv — hpc, ux, auth, secrets, venv.
- 2026-10-20 — Post-implementation issue status comment is part of delivery — workflow, github, communication, template.

## 2026-10-20 — HPC queue selection: p1 by default, no queue-hopping

- Context: an agent killed pending jobs on `p1` and `gpua40` to chase a shorter “jobs ahead” snapshot on `gpua10`; queue-depth estimates are noisy, the shuffle loses position, and the user prefers one queue unless there is a real reason.
- Decision: the `dtu-hpc` skill defaults GPU batch work to `p1`. Switch only for explicit user instruction or a hard resource mismatch (GPU model/memory, walltime, access/quota), document the reason once, and make at most one deliberate switch. Do not kill pending/running jobs solely to chase a shorter queue.
- Alternatives: pick the queue with the shortest estimated wait each time (noisy and churn-heavy; rejected); always use the fastest hardware queue regardless of fit (wastes scarce resources; rejected); leave it implicit (the observed over-indexing recurs; rejected).
- Refs: #31.
- Tags: hpc, queues, workflow, guardrails.

## 2026-10-20 — HPC scheduling: one job by default, arrays only for throughput

- Context: the skill said “use arrays for sweeps” without a decision rule, biasing toward arrays; arrays create N queue entries with no co-scheduling guarantee, while one job holds a single allocation and amortizes setup/model loading.
- Decision: default to one job with an internal loop; chunk into roughly 2–8 jobs when the total exceeds one walltime; use an array only for many substantial independent units where parallel throughput matters, always capped with `%K`; never array tiny, ordered, or single-node/multi-GPU work.
- Alternatives: always array (queue churn and repeated setup; rejected); always one job (cannot exceed walltime and loses throughput; rejected); leave it implicit (the array bias recurs; rejected).
- Refs: #33; PR #34.
- Tags: hpc, scheduling, arrays, workflow, guardrails.

## 2026-10-21 — HF cache warming belongs on compute nodes; no hpc cache yet

- Context: a login-node `snapshot_download` hung silently for 10 minutes with no cache growth, while the same project downloaded weights from compute nodes. Bounded reproduction on 2026-10-21: system Python hung in `urllib3` `create_connection`; forcing IPv4 fixed it; a project venv succeeded, so this is not a blanket login-node block.
- Decision: document the conditional login-node HF hang, its bounded xet/IPv4 checks, and the required “cache on compute, then run offline” ordering. Make `timeout 60` the hard cap for any login-node cache attempt and capture a faulthandler stack if it recurs. Decline `hpc cache`/`hpc fetch` for now because cache path, revision, token, and job-dependency choices are project-specific; revisit if the friction recurs.
- Alternatives: add a generic cache command now (scope creep and ambiguous semantics; rejected); declare login-node downloads blocked (project venv succeeds; rejected); leave the trap undocumented (it silently wastes login-node time; rejected).
- Refs: #37; PR #40.
- Tags: hpc, huggingface, downloads, login-node, offline, workflow.

## 2026-10-21 — HPC GPU selection: verify torch arch, V100 last resort

- Context: a `gpuv100` load check failed with `no kernel image` because torch 2.14.1 has no `sm_70` kernels; an L40S FP8 failure was initially attributed to arch but was a missing `kernels` 0.17.x extra.
- Decision: document compute capability per GPU queue and treat V100 as a last resort that requires a deliberately pinned `sm_70` torch build; smoke prints device capability and torch arch list; FP8 requires `sm_89`+ plus the compatible `kernels` extra (or bf16 loading).
- Alternatives: declare V100 universally unusable (too absolute; pinned builds may work; rejected); only document the error signatures (misses queue-selection cost; rejected); add an arch check to `hpc doctor` (no job/checkpoint context; declined).
- Refs: #35; PR #38.
- Tags: hpc, gpu, arch, fp8, troubleshooting.

## 2026-10-21 — HPC CLI: arrays are first-class, uncapped arrays refused

- Context: a 13-model sweep exposed four array frictions: `hpc logs` assumed a single log name, no-arg `hpc status` used `bstat` instead of `bjobs -w`, `hpc pull` copied `code/` and broke local test discovery, and `hpc submit` accepted uncapped arrays without warning.
- Decision: `hpc submit` refuses uncapped arrays by default (`--allow-uncapped` is the explicit exception), `hpc logs` discovers per-element files and supports `--index`, `hpc status` uses `bjobs -w` for all jobs and `bstat <id>` for one, and `hpc pull` skips `code/` unless `--include-code` is passed. Queue overrides still warn.
- Alternatives: warning-only array lint (too easy for agents to ignore; rejected); auto-inserting `%K` (silently changes semantics; rejected); keeping `code/` in pulls (duplicates tests and breaks `pytest`; rejected).
- Refs: #36; PR #39.
- Tags: hpc, cli, arrays, logs, pull, status.

## 2026-10-21 — HPC monitoring: local watcher plus event feed

- Context: jobs survive SSH disconnects, but nobody notices completion/failure; the human had to monitor and prompt the agent, and a crashed job could be mistaken for running.
- Decision: ship a two-layer MVP: `hpc watch` polls the ledger via `bjobs`, detects terminal states and stale RUN logs, and writes local events; `hpc events --unread` is the agent-facing feed. No job-side wrapper, auto-resubmit, `bkill`, or merge. Start under tmux; delete the commands and `.git/hpc/events*` to scrap it.
- Alternatives: a subagent as the primary monitor (session-bound, cannot survive a closed CLI or sleep; rejected); job-side status wrapper first (useful later, but not needed for terminal-state detection; deferred); LSF email only (does not wake the agent or provide logs; rejected).
- Refs: #41; PR #42.
- Tags: hpc, monitoring, watcher, events, agent, workflow.

## 2026-10-22 — Distill decision log into archive, keep recent entries

- Context: `decisions.md` had reached 123 lines, past the ~100-line pruning threshold in `AGENTS.md` §1.8.
- Decision: move the 2026-10-16 through 2026-10-20 entries verbatim to `decisions-archive.md` and leave a one-line index here; recent entries stay inline. History is preserved, nothing is rewritten.
- Alternatives: delete old entries (violates append-only; rejected); rewrite entries into summaries in place (rewrites history; rejected); keep appending (crosses the threshold again; rejected).
- Refs: #54.
- Tags: decisions, maintenance, docs.

## 2026-10-22 — Standardize typed commit prefixes

- Context: commit history mixed styles (`fix:`, `docs:`, `hpc:`, `decisions:`), and the contract only said to match repo style, so agents inferred conventions independently and could diverge across projects.
- Decision: §3 now requires `<type>: <imperative summary>` with the type matching the branch type (`feat`, `fix`, `docs`, `test`, `refactor`, `chore`), an optional scope (`fix(hpc): ...`), and a subject under ~72 characters; merge commits are exempt. Contract → v1.5.
- Alternatives: leave it implicit (drift recurs; rejected); mandatory Conventional Commits scopes (too rigid for small repos; rejected); free-form area prefixes like `hpc:` (ambiguous type; rejected).
- Refs: #58; PR #59.
- Tags: git, commits, workflow, template.

## 2026-10-22 — hpc status defaults to a compact job table

- Context: raw `bjobs -w` exposed redundant `USER`/`FROM_HOST`/`EXEC_HOST` columns while omitting the run start time, making the common status check noisy and less useful.
- Decision: `hpc status` now renders `JOBID STAT QUEUE JOB_NAME SUBMIT_TIME START_TIME ELAPSED` from `bjobs -json`, merging array indexes into the job ID; `--hosts` adds `EXEC_HOST`/`FROM_HOST`; `--detail` retains `bstat` for one job's pending reasons and array history.
- Alternatives: keep `bjobs -w` (no start time; noisy; rejected); parse fixed-width `bjobs` columns (fragile; rejected); use `bstat` for everything (no compact all-job view; rejected); include hosts by default (wide and rarely needed; rejected).
- Refs: #60; PR #61.
- Tags: hpc, cli, status, ux.

## 2026-10-22 — Verify SSH master health with a bounded remote probe

- Context: `ssh -O check` can report success for a stale master after sleep or a network change, so `hpc login`/`ensure` claimed authentication while subsequent commands failed.
- Decision: `ensure` follows the socket check with a 10 s `BatchMode=yes` remote `true` probe; a stale master is closed and re-authenticated, or fails with `ssh -O exit ... && hpc login` when opening is disabled. The wait loop is deadline-based and never reports the master up until both checks pass.
- Alternatives: trust `ssh -O check` (the bug; rejected); always start a new master (ControlSocket conflict; rejected); drop multiplexing (breaks one-auth-per-session; rejected); prompt during the probe (watchers cannot authenticate; rejected).
- Refs: #44; PR #62.
- Tags: hpc, auth, ssh, reliability.

## 2026-10-22 — Make secret writes failure-aware and atomic

- Context: `hpc secret set` read the remote file locally with `check=False`, merged possibly-empty output, and wrote directly to the final path; a failed read could delete every other key, and a disconnect or concurrent call could truncate or lose updates.
- Decision: move the merge to the cluster under `flock`; require a readable regular file if one exists, write a mode-600 temp file in the same directory, and atomically rename it. Send the value over stdin, filter `secret list` to valid `NAME=value` keys, and abort rather than returning partial data on read failure.
- Alternatives: keep local merge with a read-back/revision check (still races between read and write; rejected); `mkdir` lock directory (stale after crashes; rejected); direct `chmod` after overwrite (readable window remains; rejected).
- Refs: #45; PR #63.
- Tags: hpc, secrets, atomicity, security, reliability.

## 2026-10-22 — Layer project secrets over user-wide defaults

- Context: all secrets lived in one per-user file, so project-specific credentials were readable by every job of that user and could not be scoped without editing the global file.
- Decision: keep `~/.config/dtu-hpc/secrets.env` for user-wide values and add `~/.config/dtu-hpc/projects/<repo-key>.env`, where the key is a sanitized repo name plus a short hash of the credential-stripped `origin` URL. `secret set --project` writes the project file; jobs source global then project so project values win. `secret list` stays global-only for compatibility, with `--project` and `--all`; `doctor` checks both files.
- Alternatives: replace the global file entirely (breaks user-wide credentials; rejected); per-project config files on the Mac (does not travel to jobs; rejected); no hash suffix (same-named repos collide; rejected); claim access isolation (same Unix user can read every project file; rejected).
- Refs: #64; PR #65.
- Tags: hpc, secrets, scopes, security, config.

## 2026-10-22 — Bootstrap from the installed skill; parse included SSH configs

- Context: the documented bootstrap path resolved `AGENTS.md` two levels above the installed skill symlink (the skills directory, not the kit), omitted the HPC templates and `.gitignore`/`experiments.jsonl`, and `hpc init` missed aliases placed in `~/.ssh/config.d/` through `Include`.
- Decision: resolve the skill with `realpath` and run a stdlib-only `bootstrap.py` that copies the contract, ignore file, README skeleton, `.github/`, and LSF/SSH templates, creates `experiments.jsonl`, and supports `--dry-run`/`--force`. `dtu_aliases()` recursively expands relative/globbed `Include` files with a cycle guard. New project READMEs include the HPC quickstart and keep `runs/` ignored.
- Alternatives: keep teaching manual copies (drifts from the kit; rejected); use `ssh -G` for alias discovery (extra host/alias assumptions; rejected); vendor `bin/hpc` into every project (duplicates the CLI; rejected); require `--ssh-host` in the main flow (defeats detection; rejected).
- Refs: #47; PR #66.
- Tags: bootstrap, skills, ssh, docs, workflow.

## 2026-10-22 — Use one mutable project venv with an env manifest

- Context: #50 found `sync-env` contradicted the login-node rule and the ledger could not identify the package state; #67 then exposed the forced 3.11.9 interpreter breaking projects that require >=3.12.
- Decision: keep one mutable venv per project. Hash the environment inputs from `HEAD`, store an atomic remote manifest with input/lock/SHA/timestamp and uv/Python versions, no-op when it matches, and otherwise run bounded `uv sync --locked`. `submit` and `doctor` fail stale/missing envs; the ledger records the env identity. Let uv resolve Python from `.python-version`/`requires-python` instead of forcing a login module.
- Alternatives: per-lock venvs (hardlinks made same-lock copies cheap, but retention/disk complexity; rejected); queued CPU build (queue wait blocks onboarding; rejected); force the login Python with `--python` (breaks >=3.12; rejected); auto-sync during submit (races and hides changes; rejected); adopt manifest-less venvs (cannot prove identity; deferred).
- Refs: #50, #67; PR #68.
- Tags: hpc, sync-env, venv, manifest, python, reproducibility, workflow.

## 2026-10-23 — Desktop widget: native WidgetKit, app writes a snapshot

- Context: #71 wants an at-a-glance DTU HPC job view without SwiftBar, Übersicht, or other runtimes; the sandboxed widget cannot run SSH.
- Decision: a menu-less `LSUIElement` host app polls `hpc status --json` every 5 min and atomically writes `~/.local/state/dtu-hpc/widget.json`; the WidgetKit extension only reads that file via a read-only home-relative exception. `widget/project.yml` (XcodeGen) is the source of truth and the generated `.xcodeproj` is committed so Xcode alone builds it. Launch at login uses `SMAppService.mainApp`, which cannot pass `--background`, so the login launch shows the window.
- Alternatives: SwiftBar/Übersicht (third-party runtime; rejected); widget running SSH itself (sandbox cannot use the ControlMaster socket; rejected); LaunchAgent plist for `--background` (extra plumbing against the stated SMAppService requirement; deferred, revisit if the login window annoys).
- Refs: #71.
- Tags: widget, hpc, swift, workflow, auth.

## 2026-11-02 — Preflight prints effective resources; secrets are written exported

- Context: one project lost a night to four job-configuration failures, all
  silently wrong until the cluster rejected them: `rusage[mem]` charged per slot
  (8 x 48 GB = 384 GB reserved, invisible in every LSF view until the job's
  epilogue), `-M` above the site's rusage+1 GB rule, secrets files sourced without
  `set -a` (token set in the shell, absent from `os.environ`, a gated dataset
  silently dropped from a benchmark), and templates/docs that taught the first two.
- Decision: `hpc submit` (and `--dry-run`) prints
  `resources: <slots> x <mem> = <total GB>`; refuses `-M` above rusage + 1 GB and
  secrets sourced without `set -a`; warns above a 128 GB aggregate. `hpc secret
  set` writes `export NAME=value` and upgrades bare lines on rewrite;
  `secret list` accepts both. Templates and skill docs corrected.
- Decision: the interactive check is no longer optional. A code path must not
  first execute with real inputs in a batch slot — those failures are seconds on a
  shared node and a queue cycle in batch.
- Alternatives: leaving it to the operator's attention (rejected: it failed
  exactly once per project and cost hours each time); computing totals on the
  cluster after `bsub` (rejected: too late, and `bjobs -l` does not show them);
  requiring a new `--allow-big-mem` flag (deferred: no legitimate case seen yet).
- Refs: #75.
- Tags: hpc, lsf, resources, secrets, preflight, templates.

## 2026-11-05 — `hpc exec` runs detached on the cluster, not through the SSH master

- Context: agents cannot use tmux-based `hpc shell`/`hpc gpu`; a manual `bsub -Is` over the ControlMaster hung and killed the master (#77).
- Decision: `hpc exec` writes a command script and a wrapper to the cluster, launches the wrapper under `setsid` using `bsub -I` (no pty, no `-W` on `hpcint*`), and polls the log with short SSH calls. Timeout and Ctrl-C `bkill` the job by name; the master is checked afterwards.
- Alternatives: `bsub -Is` or `qrsh` through the master (rejected: both failed in the field); a long-held streaming ssh (rejected: ties up the master).
- Refs: #77.
- Tags: hpc, exec, interactive, ssh, agents.

## 2026-12-01 — vLLM on p1: pin PyPI wheels, match `-M` to rusage

- Context: other agents lost time on vLLM smoke tests on `p1`. Nightly vLLM with a `cu132` torch index needed `LD_LIBRARY_PATH` surgery, and `--torch-backend=auto` picked CPU torch on batch nodes.
- Decision: document `vllm==0.34.0` from PyPI (torch 2.14.0, CUDA 13.0, no extra index). Verified on `p1i` and batch `p1` (job 30522748: `SMOKE OK`, ready in 311 s). Set `#BSUB -M` equal to the per-slot `rusage[mem]`, because the site esub rejects more than 5% above usage. Keep `TMPDIR` short, because ZMQ socket paths are limited to 107 bytes.
- Alternatives: nightly vLLM with a cu132 index (fragile, needs manual library paths; rejected); `-M` 1 GB above rusage per the older skill rule (rejected by esub); a non-root `examples/<x>/` project (cannot be submitted, since the env manifest reads the repo-root `uv.lock`; documented, not fixed).
- Refs: #86.
- Tags: hpc, vllm, p1, resources, esub, workflow.
