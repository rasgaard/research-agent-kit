# Decisions

Append-only log. Entries follow the `AGENTS.md` §1.8 format (date-title heading, then Context / Decision / Alternatives / Refs / Tags). Never rewrite history — record reversals as new entries. Decisions made before this log exists (issues/PRs #1–#14) live in the merged PR history.

Older entries (2026-10-16 through 2026-10-23) moved verbatim to [`decisions-archive.md`](decisions-archive.md) on 2026-10-22 (#54) and 2026-12-03 (#51) to keep this file under the ~100-line threshold. Compact index:

- 2026-10-16 — Long runs report plain progress lines, not bars — progress, ux, agents.
- 2026-10-16 — Contract version marker, starting at v1.0 — template, versioning.
- 2026-10-16 — No home-grown trackio skill — use trackio's official one — tracking, skills, maintenance.
- 2026-10-16 — Bootstrap revamp: no `experiment` label, pytest seeded, README skeleton — bootstrap, workflow, template.
- 2026-10-16 — Contract cleanup: de-duplicated rules, §1.4 bulleted, logs split into §1.8 — template, cleanup, versioning.
- 2026-10-19 — DTU HPC: local-first control plane, one auth per session — hpc, workflow, auth, sync.
- 2026-10-20 — HPC storage: BeeGFS default, project NFS override — hpc, storage, workflow.
- 2026-10-20 — HPC first-run: detect the SSH alias, store secrets remotely, sync one venv — hpc, ux, auth, secrets, venv.
- 2026-10-20 — Post-implementation issue status comment is part of delivery — workflow, github, communication, template.

- 2026-10-20 — HPC queue selection: p1 by default, no queue-hopping — hpc, queues, workflow, guardrails.
- 2026-10-20 — HPC scheduling: one job by default, arrays only for throughput — hpc, scheduling, arrays, workflow, guardrails.
- 2026-10-21 — HF cache warming belongs on compute nodes; no hpc cache yet — hpc, huggingface, downloads, login-node, offline, workflow.
- 2026-10-21 — HPC GPU selection: verify torch arch, V100 last resort — hpc, gpu, arch, fp8, troubleshooting.
- 2026-10-21 — HPC CLI: arrays are first-class, uncapped arrays refused — hpc, cli, arrays, logs, pull, status.
- 2026-10-21 — HPC monitoring: local watcher plus event feed — hpc, monitoring, watcher, events, agent, workflow.
- 2026-10-22 — Distill decision log into archive, keep recent entries — decisions, maintenance, docs.
- 2026-10-22 — Standardize typed commit prefixes — git, commits, workflow, template.
- 2026-10-22 — hpc status defaults to a compact job table — hpc, cli, status, ux.
- 2026-10-22 — Verify SSH master health with a bounded remote probe — hpc, auth, ssh, reliability.
- 2026-10-22 — Make secret writes failure-aware and atomic — hpc, secrets, atomicity, security, reliability.
- 2026-10-22 — Layer project secrets over user-wide defaults — hpc, secrets, scopes, security, config.
- 2026-10-22 — Bootstrap from the installed skill; parse included SSH configs — bootstrap, skills, ssh, docs, workflow.
- 2026-10-22 — Use one mutable project venv with an env manifest — hpc, sync-env, venv, manifest, python, reproducibility, workflow.
- 2026-10-23 — Desktop widget: native WidgetKit, app writes a snapshot — widget, hpc, swift, workflow, auth.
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

## 2026-12-03 — Make scratch cleanup a standing agent rule

- Context: agents left an 8.8 GiB one-off test venv and 84.6 GiB of run snapshots on `/work3`, which reached its 300 GiB quota. The kit had `hpc scratch`/`hpc clean` but no instruction to use them or to remove one-off environments.
- Decision: contract v1.6 adds a §2 rule and a pre-review checklist item to delete one-off venvs, scratch dirs, caches, and temp files (or report why they remain). The DTU skill guardrails and `scratch.md` say how: `hpc scratch`, `hpc clean` dry-run first, `hf cache delete` for one-off models, and test venvs are not project venvs.
- Alternatives: leave it to individual project READMEs (recurred; rejected); make `hpc clean` automatic (deletion needs review; rejected); only document the commands (the commands existed and were not used; rejected).
- Refs: #97.
- Tags: hpc, scratch, cleanup, workflow, contract.

## 2026-12-03 — Make kit feedback a standing agent habit

- Context: agents worked around missing commands and outdated docs silently; the human had to ask "is there anything you would change?" to surface it.
- Decision: contract v1.7 adds §1.9 "Notice and file improvements" with the exact self-question, triggers, and noise guardrails; every PR carries a `Kit friction:` line; the checklist requires it; a `kit-feedback` issue template ships in the kit and in the bootstrap templates.
- Alternatives: rely on the human's retrospective question (reactive; rejected); a vague "be proactive" instruction (no trigger or slot; rejected); a separate feedback log file (another artefact to maintain; rejected).
- Refs: #99.
- Tags: workflow, github, feedback, template, contract.

## 2026-12-03 — Drop the per-PR Kit friction line

- Context: v1.7 added a mandatory `Kit friction:` line to every PR; the maintainer judged it too heavy for routine PRs and preferred the opt-in feedback route.
- Decision: contract v1.8 removes the line and the checklist item. §1.9 keeps the self-question and triggers; the `kit-feedback` issue template and label stay. Without tooling-repo access, the agent tells the human in the thread.
- Alternatives: keep the line only on agent-authored PRs (still noisy; rejected); drop the feedback rule entirely (loses the useful part; rejected).
- Refs: #99, #101; PR #100.
- Tags: workflow, github, feedback, template, contract.

## 2026-12-18 — Forbid agent use of shared interactive GPU queues

- Context: DTU HPC admins emailed that `gpua100i` is only meant to be used through `a100sh`; the DTU HPC skill had listed `gpua100i`/`p1i` as `hpc exec` examples, and an agent submitted long jobs directly to those interactive partitions.
- Decision: Document a hard guardrail in `skills/dtu-hpc/SKILL.md`, `references/queues.md`, `references/vllm.md`, and the README: agents must never target shared interactive GPU partitions (`gpua100i`, `p1i`, ...) with `hpc exec`/`bsub`; `gpua100i` is `a100sh`-only, `hpc exec` is only for short CPU `hpcint` checks, and GPU work/smokes go through batch `hpc submit` on `p1` (or ask the human for `a100sh`/`hpc gpu p1`).
- Alternatives: Keeping the CLI allowing `hpc exec -q gpua100i` for humans was preferred; docs-only guardrail is minimal and preserves human workflows. A CLI hard-block could be a follow-up if misuse recurs.
- Refs: #103, PR #104
- Tags: hpc, queues, gpua100i, a100sh, guardrails, docs

## 2026-12-18 — Enforce interactive-GPU queue refusal in hpc CLI

- Context: Documentation alone was insufficient to stop agent jobs targeting shared interactive GPU partitions (`gpua100i`, `p1i`), so the kit needs a programmatic guard in addition to the skill text.
- Decision: `hpc exec` refuses any interactive `*i` queue except CPU `hpcint*`; `hpc submit` computes the effective queue after `--queue` overrides and refuses interactive GPU partitions before SSH submission or dry-run. Errors name `a100sh` (`gpua100i` rule) and point to batch `hpc submit` on `p1` or human `hpc gpu`. Added CLI tests (118 tests pass) and updated docs to state the enforcement.
- Alternatives: Warning-only rejected because it can be ignored during long agent sessions; an opt-in override flag was not added because the DTU admin restriction is a hard policy; CPU `hpcint` and batch queues remain unaffected.
- Refs: #103, PR #104
- Tags: hpc, queues, gpua100i, a100sh, guardrails, cli
