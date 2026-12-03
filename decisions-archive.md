# Decisions archive

Earlier entries from `decisions.md`, moved verbatim on 2026-10-22 (#54) and 2026-12-03 (#51) to keep the active log under the ~100-line pruning threshold in `AGENTS.md` §1.8. The append-only rule still applies: do not edit archived entries; add new decisions to `decisions.md`.

## 2026-10-16 — Long runs report plain progress lines, not bars

- Context: no contract guidance for long experiment runs; agent-captured output is non-TTY, so tqdm-style bars degrade into redraw spam.
- Decision: scripts log one plain line every 15–60 s (`step/total, %, rate, metric, elapsed, eta`), flushed; runs past the tool timeout detach to a log and are polled/relayed. No tqdm, no dashboards.
- Alternatives: tqdm default (~58 KB/min captured), tqdm `disable=None` (silent when captured), trackio-style dashboards (dependency + doesn't fix capture; deferred).
- Refs: #13, #14.
- Tags: progress, ux, agents.

## 2026-10-16 — Contract version marker, starting at v1.0

- Context: consumers copy `AGENTS.md` once at bootstrap; nothing identifies which revision a repo holds.
- Decision: line 3 of `AGENTS.md` reads `Contract vX.Y (date)`; minor bumps for template changes, major for breaking; README documents the policy.
- Alternatives: no marker (drift invisible), external changelog (consumers still can't tell what they copied).
- Refs: #15.
- Tags: template, versioning.

## 2026-10-16 — No home-grown trackio skill — use trackio's official one

- Context: #19 proposed an on-demand trackio skill, drafted in #20. A subagent evaluation found that trackio ships its own official agent skill (`trackio skills add`), and that an agent following those official docs independently converged on the same patterns the draft encoded.
- Decision: delete the drafted `skills/trackio/`; the official skill install (`uvx trackio skills add --opencode --global`) is part of kit skill setup in the README (per-project install documented as the alternative). The kit keeps no duplicate of upstream docs — the workflow rules that matter (§2 progress lines, §1.8 `experiments.jsonl`, dependency approval) already live in `AGENTS.md`.
- Alternatives: keep the draft for contract integration (mostly duplication; rejected), maintain a forked copy of the upstream docs (maintenance burden; rejected).
- Refs: #19, #20.
- Tags: tracking, skills, maintenance.

## 2026-10-16 — Bootstrap revamp: no `experiment` label, pytest seeded, README skeleton

- Context: the auto-created `experiment` label got applied indiscriminately (even documentation issues), bootstrapped repos had no runnable test command for the first PR's §3 requirement, and project READMEs had no shared structure for returning readers or fresh agents.
- Decision: drop the label everywhere it was bootstrapped (creation step, issue-template auto-label, §1 example; contract → v1.1). Bootstrap now seeds `uv add --dev pytest` + a placeholder `tests/test_smoke.py`, records `uv run pytest` in the README, starts the project README from `templates/README.md` (goal / commands / layout / where things live / glossary), sets the repo description from the goal, enables `--delete-branch-on-merge`, and linearizes the steps (files → commit → remote → first issue → PR) with an explicit no-remote path.
- Alternatives: better labeling instructions (the spam persisted; rejected); defer test setup to the first real PR (first review had nothing runnable; rejected); free-form READMEs (a shared front-page structure helps multi-agent repos; rejected).
- Refs: #21.
- Tags: bootstrap, workflow, template.

## 2026-10-16 — Contract cleanup: de-duplicated rules, §1.4 bulleted, logs split into §1.8

- Context: an independent audit of `AGENTS.md` flagged one dense paragraph (six rules), rules stated twice (review nits, docs, tests, §5 echoes of §1.2/§2), a misfiled checklist item, and a §1.7 heading covering mostly logging formats.
- Decision: §1.4 became bullets; review-nits merged into §1.3; checklist docs/tests items became section refs (`(see §1.5)`, `(see §3)`); §5 keeps only rules with no other home (force-push/rebase/merge-own, scope growth, invented citations); branch cleanup moved to §1.2; new §1.8 "Log decisions and results as you go" owns both log formats. Contract → v1.2; §1.7 refs updated to §1.8 across README/decisions/templates.
- Alternatives: relocating the format blocks into `skills/` (the audit's main cut — bigger change, deferred); keeping the checklist self-contained (refs follow the file's existing dedup pattern, e.g. §5's "(see §1.2)"); acting on the remaining audit findings ("green", approval-gate lists, `experiments.jsonl` bootstrap gap) — out of scope, candidates for follow-up issues.
- Refs: #23.
- Tags: template, cleanup, versioning.

## 2026-10-19 — DTU HPC: local-first control plane, one auth per session

- Context: managed work Mac (SSH/CLI only, no VPN/always-on relay) and a flaky connection made login-node work painful; DTU requires key + key passphrase + DTU password outside campus, so unattended passwordless access is impossible.
- Decision: add `bin/hpc` + `skills/dtu-hpc` to the kit. Code ships as an immutable `git archive` snapshot at a SHA (no HPC GitHub credentials); ControlMaster/ControlPersist gives one auth per session; batch jobs are LSF-owned and survive drops; interactive work lives in `tmux`; data via revision-pinned HF with a `/work3` cache.
- Alternatives: always-on DTU relay/Tailscale (needs hardware + policy approval; rejected for now); remote git clone + deploy keys (extra secret surface; rejected); rsync code trees/Syncthing (drift; rejected); storing the DTU password for autossh (security regression; rejected).
- Refs: #25.
- Tags: hpc, workflow, auth, sync.

## 2026-10-20 — HPC storage: BeeGFS default, project NFS override

- Context: `$HOME` is `/zhome` with selective symlinks (`.cache`, `repos`, `.vscode-server`) into `/work3`; `/dtu/p1/roraa` is a 60T project scratch already holding `patientsim-scratch` and `ppl-lies-scratch`.
- Decision: keep the kit's default on `/work3` (BeeGFS is faster for code snapshots and uv venvs, and the kit is small); reserve `/dtu/p1` for data-heavy projects. `remote_root` and the example job's `SCRATCH` are overridable per project.
- Alternatives: move everything to `/dtu/p1` (slower venv installs, no benefit for a small tooling repo; rejected); put venv/caches on `/dtu/p1` while code stays on `/work3` (extra split for no gain; rejected).
- Refs: #25.
- Tags: hpc, storage, workflow.

## 2026-10-20 — HPC first-run: detect the SSH alias, store secrets remotely, sync one venv

- Context: the first real `dtu-hpc` use hit avoidable friction: config defaulted to an alias the install never created, `doctor` could prompt while checking a stale master, local API-key exports did not cross `hpc submit`, and the shared venv path was undocumented.
- Decision: `hpc init` detects an existing DTU `Host`/`HostName` in `~/.ssh/config` (or accepts `--ssh-host`) and refuses to invent a broken `dtu` default; `hpc doctor` uses `BatchMode` and reports a dead/stale socket without prompting; `hpc secret set NAME` writes `~/.config/dtu-hpc/secrets.env` on the cluster via stdin with mode 600; `hpc sync-env` ships `HEAD` and runs `uv sync --frozen` into the configured shared venv; jobs render `{{VENV}}`, `{{HF_HOME}}`, `{{UV_CACHE}}`, and `{{SECRETS}}`.
- Alternatives: keep the `dtu` config default with a warning (still fails first-run; rejected); rely on local env forwarding (does not cross SSH; rejected); store secrets in argv or the repo (leaks; rejected); rebuild the venv per job (wasteful; rejected).
- Refs: #27.
- Tags: hpc, ux, auth, secrets, venv.

## 2026-10-20 — Post-implementation issue status comment is part of delivery

- Context: #27 was implemented and its PR opened, but the issue thread stayed silent until the human explicitly asked for a status update; §1.5 encouraged thread updates without making the post-PR comment a required step.
- Decision: §1.3 now requires an immediate short issue comment after opening the PR — PR link, what landed, verification, caveats — before reporting back in chat; the pre-review checklist includes it. Contract → v1.3.
- Alternatives: rely on the PR link/title alone (reviewers lose the issue-thread context and verification summary; rejected); leave it to §1.5's general "intermediate results" guidance (too easy to skip; rejected).
- Refs: #29.
- Tags: workflow, github, communication, template.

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

